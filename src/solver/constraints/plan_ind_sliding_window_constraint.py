import logging
from collections import defaultdict


class PlanIndSlidingWindowConstraint:
    """
    PLANEJAMENTO INDIVIDUAL COMO TETO

    Regras:
      1. O professor recebe NO MÁXIMO o valor da coluna Plan_Ind (pode ficar abaixo, inclusive zero).
         Por isso esta camada nunca torna o modelo INFEASIBLE.
      2. O planejamento não pode cair sobre:
         - aula do professor;
         - reunião coletiva em que ele foi convocado;
         - PA/PV dos anos em que atua e atividades avulsas;
         - horário marcado como indisponível na planilha.
      3. Dia que tiver só planejamento conta no Max Dias (feito pelo MaxDiasConstraint,
         que recebe plan_ind_vars).

    Cobrir janelas e agrupar em pares são PREFERÊNCIAS, tratadas no
    TeacherCompactnessObjective, que recebe plan_ind_vars.

    Saída usada pelas outras camadas:
      self.plan_ind_vars = {PROFESSOR: {"SEG_1": bool_var, ...}}
    """

    INVALIDOS = {"", "NONE", "NAN", "A DEFINIR"}

    def __init__(self, model, variables, base, reuniao_vars=None):
        self.model = model
        self.variables = variables  # {bloco.id: {slot_inicio_id: bool_var}} -> marca o INÍCIO do bloco
        self.base = base
        self.reuniao_vars = reuniao_vars or {}  # {plan.nome: {slot_id: bool_var}} -> marca OCUPAÇÃO
        self.plan_ind_vars = {}
        self.metas = {}

    # ==================================================
    # APOIO
    # ==================================================
    def _norm(self, valor):
        return "" if valor is None else str(valor).strip().upper()

    def _norm_ano(self, valor):
        ano = str(valor).strip()
        return ano[:-2] if ano.endswith(".0") else ano

    def _slot(self, dia, aula):
        return f"{self._norm(dia)}_{int(float(aula))}"

    def _clean_slot(self, slot_str):
        try:
            d, a = str(slot_str).split("_")
            return self._slot(d, a)
        except (ValueError, TypeError):
            return self._norm(slot_str)

    # ==================================================
    # METAS (TETO)
    # ==================================================
    def _carregar_metas(self):
        metas = {}
        for prof in self.base.professores:
            nome = self._norm(prof.nome)
            if nome in self.INVALIDOS:
                continue
            try:
                meta = int(float(getattr(prof, "plan_ind", 0)))
            except (TypeError, ValueError):
                continue
            if meta > 0:
                metas[nome] = meta
        return metas

    # ==================================================
    # MAPA EXATO (TURMA, COMPONENTE) -> PROFESSORES
    # Mesmo critério do MaxDiasConstraint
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
    # SLOTS BLOQUEADOS: PA/PV, AVULSAS E INDISPONIBILIDADE
    # ==================================================
    def _slots_fantasmas(self):
        fantasmas = defaultdict(set)

        # Atividades avulsas
        for ativ in getattr(self.base, "atividades_avulsas", []) or []:
            p_nome = self._norm(ativ.professor)
            if p_nome in self.INVALIDOS:
                continue
            try:
                a_ini = int(float(ativ.aula_inicial))
                a_fim = int(float(ativ.aula_final))
            except (TypeError, ValueError):
                continue
            for a in range(a_ini, a_fim + 1):
                fantasmas[p_nome].add(self._slot(ativ.dia, a))

        # PA e PV por ano (chave (ano, tipo) para PA e PV não se sobrescreverem)
        projetos = defaultdict(dict)
        for rest in self.base.restricoes:
            regra = self._norm(rest.regra)
            if not (regra.startswith("PA_") or regra.startswith("PV_")):
                continue
            partes = regra.split("_")
            if len(partes) < 3:
                continue
            projetos[(self._norm_ano(partes[1]), partes[0])]["_".join(partes[2:])] = rest.valor

        slots_por_ano = defaultdict(set)
        for (ano, _tipo), props in projetos.items():
            dia = self._norm(props.get("DIA"))
            if not dia:
                continue
            try:
                a_ini = int(float(props.get("AULA_INICIAL")))
                a_fim = int(float(props.get("AULA_FINAL")))
            except (TypeError, ValueError):
                continue
            for a in range(a_ini, a_fim + 1):
                slots_por_ano[ano].add(self._slot(dia, a))

        for prof in self.base.professores:
            p_nome = self._norm(prof.nome)
            if p_nome in self.INVALIDOS or self._norm(prof.anos_atuacao) in self.INVALIDOS:
                continue
            for ano in str(prof.anos_atuacao).split(","):
                fantasmas[p_nome] |= slots_por_ano.get(self._norm_ano(ano), set())

        return fantasmas

    def _indisponibilidade(self):
        bloqueados = defaultdict(set)
        disponibilidade = getattr(self.base, "disponibilidade", None) or {}
        for prof_nome, slots in disponibilidade.items():
            p_nome = self._norm(prof_nome)
            for s in slots or []:
                bloqueados[p_nome].add(self._clean_slot(s))
        return bloqueados

    # ==================================================
    # OCUPAÇÃO POR AULAS E REUNIÕES
    # ==================================================
    def _aulas_por_prof(self, profs_alvo):
        """ {PROF: {"SEG_1": [vars de início de bloco que ocupam esse slot]}} """
        mapa = self._mapa_professores()
        resultado = {p: defaultdict(list) for p in profs_alvo}

        for bloco in self.base.blocos:
            profs = self._profs_do_bloco(bloco, mapa) & set(profs_alvo)
            if not profs:
                continue
            tamanho = int(bloco.tamanho)
            for slot_inicio_id, var_bloco in self.variables.get(bloco.id, {}).items():
                dia, aula = self._clean_slot(slot_inicio_id).split("_")
                for offset in range(tamanho):
                    slot_ocupado = self._slot(dia, int(aula) + offset)
                    for p in profs:
                        resultado[p][slot_ocupado].append(var_bloco)
        return resultado

    def _reunioes_por_prof(self, profs_alvo):
        """ {PROF: {"SEG_1": [vars de ocupação de reunião]}}. Sem projeção: já é slot a slot. """
        resultado = {p: defaultdict(list) for p in profs_alvo}
        if not self.reuniao_vars:
            return resultado

        from src.domain.matchers import PlanejamentoMatcher
        matcher = PlanejamentoMatcher(self.base)
        planos = {p.nome: p for p in getattr(self.base, "planejamentos", []) or []}

        for nome_plan, slots_dict in self.reuniao_vars.items():
            plan = planos.get(nome_plan)
            if not plan:
                continue
            convocados = {self._norm(p) for p in matcher.filtrar_professores(plan)}
            for p in convocados & set(profs_alvo):
                for slot_id, var_plan in slots_dict.items():
                    resultado[p][self._clean_slot(slot_id)].append(var_plan)
        return resultado

    # ==================================================
    # BUILD
    # ==================================================
    def build(self):
        logging.info("🗂️ Construindo Planejamento Individual (TETO por professor)...")

        self.metas = self._carregar_metas()
        if not self.metas:
            logging.info("   Nenhum professor com Plan_Ind maior que zero.")
            return

        profs = list(self.metas.keys())
        slot_ids = [self._slot(s.dia, s.aula) for s in self.base.slots]

        fantasmas = self._slots_fantasmas()
        indisponivel = self._indisponibilidade()
        aulas = self._aulas_por_prof(profs)
        reunioes = self._reunioes_por_prof(profs)

        sem_espaco = []
        for prof in profs:
            meta = self.metas[prof]
            self.plan_ind_vars[prof] = {}
            bloqueados = fantasmas.get(prof, set()) | indisponivel.get(prof, set())
            livres = 0

            for slot_id in slot_ids:
                var_pi = self.model.NewBoolVar(f"pi_{prof}_{slot_id}")
                self.plan_ind_vars[prof][slot_id] = var_pi

                # PA/PV, avulsas e indisponibilidade
                if slot_id in bloqueados:
                    self.model.Add(var_pi == 0)
                    continue
                livres += 1

                # Não sobrepõe aula (cada var de aula é excludente com o planejamento)
                for v_aula in aulas[prof].get(slot_id, []):
                    self.model.AddBoolOr([var_pi.Not(), v_aula.Not()])

                # Não sobrepõe reunião coletiva
                for v_reuniao in reunioes[prof].get(slot_id, []):
                    self.model.AddBoolOr([var_pi.Not(), v_reuniao.Not()])

            # TETO: nunca mais que o Plan_Ind
            self.model.Add(sum(self.plan_ind_vars[prof].values()) <= meta)

            if livres < meta:
                sem_espaco.append(f"{prof} (Plan_Ind {meta}, slots possíveis {livres})")

        logging.info(f"   Professores com teto de planejamento: {len(profs)}")
        if sem_espaco:
            logging.warning(
                "   ⚠️ Professores que não conseguem atingir o teto nem com a semana vazia "
                "(não trava o horário, só informa): " + "; ".join(sem_espaco)
            )
