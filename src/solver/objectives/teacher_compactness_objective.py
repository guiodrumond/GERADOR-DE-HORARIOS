import logging
from collections import defaultdict


class TeacherCompactnessObjective:
    """
    COMPACTAÇÃO DO HORÁRIO DOS PROFESSORES

    1. Penaliza JANELAS reais: slot vazio entre a primeira e a última ocupação do dia.
       Ocupação = aula, reunião coletiva (só convocados) ou planejamento individual.
       Assim o solver é incentivado a cobrir janelas com planejamento individual.
    2. Penaliza PLANEJAMENTO ISOLADO: slot de planejamento sem outro planejamento
       colado no mesmo dia. Incentiva pares de planejamento.

    Prioridade: cobrir janela vale mais que agrupar.
    Uma janela de 1 aula coberta por planejamento isolado custa PESO_PLAN_ISOLADO,
    deixar a janela custa PESO_JANELA. Como PESO_JANELA > PESO_PLAN_ISOLADO, o solver cobre.
    """

    PESO_JANELA = 100
    PESO_PLAN_ISOLADO = 30

    INVALIDOS = {"", "NONE", "NAN", "A DEFINIR"}

    def __init__(
        self,
        model,
        variables,
        base,
        regras,
        objective_builder,
        reuniao_vars=None,
        plan_ind_vars=None,
    ):
        self.model = model
        self.variables = variables
        self.base = base
        self.regras = regras
        self.objective_builder = objective_builder
        self.reuniao_vars = reuniao_vars or {}
        self.plan_ind_vars = plan_ind_vars or {}

    # ==================================================
    # APOIO
    # ==================================================
    def _norm(self, valor):
        return "" if valor is None else str(valor).strip().upper()

    def _slot(self, dia, aula):
        return f"{self._norm(dia)}_{int(float(aula))}"

    def _clean_slot(self, slot_str):
        try:
            d, a = str(slot_str).split("_")
            return self._slot(d, a)
        except (ValueError, TypeError):
            return self._norm(slot_str)

    def _grade(self):
        """ {DIA: [aulas em ordem]} """
        grade = defaultdict(set)
        for s in self.base.slots:
            grade[self._norm(s.dia)].add(int(float(s.aula)))
        return {dia: sorted(aulas) for dia, aulas in grade.items()}

    # ==================================================
    # MAPA EXATO (TURMA, COMPONENTE) -> PROFESSORES
    # ==================================================
    def _mapa_professores(self):
        mapa = defaultdict(set)
        for atr in self.base.atribuicoes:
            prof = self._norm(atr.professor)
            if prof in self.INVALIDOS:
                continue
            mapa[(self._norm(atr.turma), self._norm(atr.especialidade))].add(prof)
        return mapa

    def _profs_do_bloco(self, bloco, mapa):
        profs = set()
        prof_direto = self._norm(getattr(bloco, "professor", None))
        if prof_direto and prof_direto not in self.INVALIDOS:
            profs.add(prof_direto)

        componentes = getattr(bloco, "componentes", []) or []
        if not isinstance(componentes, (list, tuple, set)):
            componentes = [componentes]

        for turma in str(bloco.turma).split("+"):
            for comp in componentes:
                profs |= mapa.get((self._norm(turma), self._norm(comp)), set())
        return profs

    # ==================================================
    # OCUPAÇÃO
    # ==================================================
    def _ocupacao(self):
        """ {PROF: {"SEG_1": [vars que ocupam o professor nesse slot]}} """
        ocupacao = defaultdict(lambda: defaultdict(list))

        # Aulas (projeta o bloco pelo tamanho)
        mapa = self._mapa_professores()
        for bloco in self.base.blocos:
            profs = self._profs_do_bloco(bloco, mapa)
            if not profs:
                continue
            tamanho = int(bloco.tamanho)
            for slot_inicio_id, var_bloco in self.variables.get(bloco.id, {}).items():
                dia, aula = self._clean_slot(slot_inicio_id).split("_")
                for offset in range(tamanho):
                    slot_id = self._slot(dia, int(aula) + offset)
                    for p in profs:
                        ocupacao[p][slot_id].append(var_bloco)

        # Reuniões coletivas (já são slot a slot)
        if self.reuniao_vars:
            from src.domain.matchers import PlanejamentoMatcher
            matcher = PlanejamentoMatcher(self.base)
            planos = {p.nome: p for p in getattr(self.base, "planejamentos", []) or []}
            for nome_plan, slots_dict in self.reuniao_vars.items():
                plan = planos.get(nome_plan)
                if not plan:
                    continue
                for p in {self._norm(x) for x in matcher.filtrar_professores(plan)}:
                    if p in self.INVALIDOS:
                        continue
                    for slot_id, var_plan in slots_dict.items():
                        ocupacao[p][self._clean_slot(slot_id)].append(var_plan)

        # Planejamento individual
        for prof, slots_dict in self.plan_ind_vars.items():
            p = self._norm(prof)
            for slot_id, var_pi in slots_dict.items():
                ocupacao[p][self._clean_slot(slot_id)].append(var_pi)

        return ocupacao

    # ==================================================
    # BUILD
    # ==================================================
    def build(self):
        logging.info("Construindo objetivo de compactação de horários para professores...")

        grade = self._grade()
        ocupacao = self._ocupacao()

        termos_janela = 0
        for prof, slots_prof in ocupacao.items():
            for dia, aulas in grade.items():
                # occ[i] = 1 se o professor está ocupado na aula i do dia (None = nunca ocupado)
                occ = []
                for aula in aulas:
                    vars_slot = slots_prof.get(self._slot(dia, aula), [])
                    if not vars_slot:
                        occ.append(None)
                        continue
                    v = self.model.NewBoolVar(f"occ_{prof}_{dia}_{aula}")
                    self.model.AddMaxEquality(v, vars_slot)
                    occ.append(v)

                # Janela na posição i: vazio, com ocupação antes e depois
                for i in range(1, len(aulas) - 1):
                    antes = [v for v in occ[:i] if v is not None]
                    depois = [v for v in occ[i + 1:] if v is not None]
                    if not antes or not depois:
                        continue

                    tem_antes = self.model.NewBoolVar(f"antes_{prof}_{dia}_{aulas[i]}")
                    self.model.AddMaxEquality(tem_antes, antes)
                    tem_depois = self.model.NewBoolVar(f"depois_{prof}_{dia}_{aulas[i]}")
                    self.model.AddMaxEquality(tem_depois, depois)

                    janela = self.model.NewBoolVar(f"janela_{prof}_{dia}_{aulas[i]}")
                    if occ[i] is None:
                        self.model.Add(janela >= tem_antes + tem_depois - 1)
                    else:
                        self.model.Add(janela >= tem_antes + tem_depois - occ[i] - 1)

                    self.objective_builder.add_term(
                        expression=janela,
                        peso=-self.PESO_JANELA,
                        descricao=f"JANELA {prof} {dia} Aula {aulas[i]}",
                    )
                    termos_janela += 1

        # Planejamento individual isolado
        termos_isolado = 0
        for prof, slots_dict in self.plan_ind_vars.items():
            pi = {self._clean_slot(k): v for k, v in slots_dict.items()}
            for dia, aulas in grade.items():
                for i, aula in enumerate(aulas):
                    var = pi.get(self._slot(dia, aula))
                    if var is None:
                        continue
                    vizinhos = []
                    if i > 0 and aulas[i - 1] == aula - 1:
                        v_ant = pi.get(self._slot(dia, aulas[i - 1]))
                        if v_ant is not None:
                            vizinhos.append(v_ant)
                    if i < len(aulas) - 1 and aulas[i + 1] == aula + 1:
                        v_prox = pi.get(self._slot(dia, aulas[i + 1]))
                        if v_prox is not None:
                            vizinhos.append(v_prox)

                    isolado = self.model.NewBoolVar(f"pi_isolado_{prof}_{dia}_{aula}")
                    self.model.Add(isolado >= var - sum(vizinhos))

                    self.objective_builder.add_term(
                        expression=isolado,
                        peso=-self.PESO_PLAN_ISOLADO,
                        descricao=f"PLAN IND ISOLADO {prof} {dia} Aula {aula}",
                    )
                    termos_isolado += 1

        logging.info(
            f"Objetivo de compactação de professores adicionado: {termos_janela} termos de janela "
            f"(peso {self.PESO_JANELA}) e {termos_isolado} termos de planejamento isolado "
            f"(peso {self.PESO_PLAN_ISOLADO})."
        )
