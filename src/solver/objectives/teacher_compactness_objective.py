import logging
from collections import defaultdict


class TeacherCompactnessObjective:
    """
    COMPACTAÇÃO DO HORÁRIO DOS PROFESSORES

    1. Penaliza JANELAS reais:
       slot vazio entre a primeira e a última ocupação do dia.

       Ocupação considerada:
       - aula;
       - reunião coletiva;
       - planejamento individual;
       - A DEFINIR.

    2. INDISPONIBILIDADE não é considerada ocupação
       para efeito de compactação, pois bloqueia o professor,
       mas não representa trabalho realizado.

    3. Penaliza PLANEJAMENTO ISOLADO:
       slot de planejamento individual sem outro planejamento
       colado no mesmo dia. Incentiva pares de planejamento.

    Prioridade:
       cobrir janela vale mais que agrupar planejamento.

       Uma janela de 1 aula coberta por planejamento isolado
       custa PESO_PLAN_ISOLADO.

       Deixar a janela custa PESO_JANELA.

       Como PESO_JANELA > PESO_PLAN_ISOLADO,
       o Solver prefere cobrir a janela.
    """

    PESO_JANELA = 100
    PESO_PLAN_ISOLADO = 30

    INVALIDOS = {
        "",
        "NONE",
        "NAN",
        "A DEFINIR",
    }

    def __init__(
        self,
        model,
        variables,
        base,
        regras,
        objective_builder,
        reuniao_vars=None,
        plan_ind_vars=None,
        a_definir_vars=None,
    ):
        self.model = model
        self.variables = variables
        self.base = base
        self.regras = regras
        self.objective_builder = objective_builder

        self.reuniao_vars = (
            reuniao_vars or {}
        )

        self.plan_ind_vars = (
            plan_ind_vars or {}
        )

        # A DEFINIR agora pode ser criado
        # dentro do próprio Solver.
        #
        # Estrutura esperada:
        #
        # {
        #     "ADONIAS": {
        #         "SEG_1": BoolVar,
        #         "SEG_2": BoolVar,
        #         ...
        #     }
        # }
        self.a_definir_vars = (
            a_definir_vars or {}
        )

    # ==================================================
    # APOIO
    # ==================================================

    def _norm(
        self,
        valor,
    ):

        return (
            ""
            if valor is None
            else str(valor).strip().upper()
        )

    def _slot(
        self,
        dia,
        aula,
    ):

        return (
            f"{self._norm(dia)}_"
            f"{int(float(aula))}"
        )

    def _clean_slot(
        self,
        slot_str,
    ):

        try:

            d, a = str(
                slot_str
            ).split("_")

            return self._slot(
                d,
                a,
            )

        except (
            ValueError,
            TypeError,
        ):

            return self._norm(
                slot_str
            )

    def _grade(
        self,
    ):
        """
        Retorna:

        {
            DIA: [aulas em ordem]
        }
        """

        grade = defaultdict(set)

        for slot in (
            self.base.slots
        ):

            grade[
                self._norm(
                    slot.dia
                )
            ].add(
                int(
                    float(
                        slot.aula
                    )
                )
            )

        return {
            dia: sorted(
                aulas
            )
            for (
                dia,
                aulas,
            )
            in grade.items()
        }

    # ==================================================
    # MAPA EXATO
    # (TURMA, COMPONENTE) -> PROFESSORES
    # ==================================================

    def _mapa_professores(
        self,
    ):

        mapa = defaultdict(set)

        for atr in (
            self.base.atribuicoes
        ):

            prof = self._norm(
                atr.professor
            )

            if prof in self.INVALIDOS:
                continue

            mapa[
                (
                    self._norm(
                        atr.turma
                    ),
                    self._norm(
                        atr.especialidade
                    ),
                )
            ].add(
                prof
            )

        return mapa

    def _profs_do_bloco(
        self,
        bloco,
        mapa,
    ):

        profs = set()

        prof_direto = self._norm(
            getattr(
                bloco,
                "professor",
                None,
            )
        )

        if (
            prof_direto
            and prof_direto
            not in self.INVALIDOS
        ):

            profs.add(
                prof_direto
            )

        componentes = (
            getattr(
                bloco,
                "componentes",
                [],
            )
            or []
        )

        if not isinstance(
            componentes,
            (
                list,
                tuple,
                set,
            ),
        ):

            componentes = [
                componentes
            ]

        for turma in str(
            bloco.turma
        ).split("+"):

            for comp in componentes:

                profs |= mapa.get(
                    (
                        self._norm(
                            turma
                        ),
                        self._norm(
                            comp
                        ),
                    ),
                    set(),
                )

        return profs

    # ==================================================
    # OCUPAÇÃO
    # ==================================================

    def _ocupacao(
        self,
    ):
        """
        Retorna:

        {
            PROF: {
                "SEG_1": [
                    vars que ocupam o professor
                    nesse slot
                ]
            }
        }

        Fontes consideradas:

        - aulas;
        - reuniões coletivas;
        - planejamento individual;
        - A DEFINIR.

        INDISPONÍVEL não entra aqui porque bloqueia
        recurso, mas não representa trabalho.
        """

        ocupacao = defaultdict(
            lambda: defaultdict(list)
        )

        # ==============================================
        # 1. AULAS
        # ==============================================
        #
        # A variável do bloco representa o INÍCIO.
        # Portanto projetamos a ocupação pelo tamanho.
        # ==============================================

        mapa = (
            self._mapa_professores()
        )

        for bloco in (
            self.base.blocos
        ):

            profs = (
                self._profs_do_bloco(
                    bloco,
                    mapa,
                )
            )

            if not profs:
                continue

            tamanho = int(
                bloco.tamanho
            )

            for (
                slot_inicio_id,
                var_bloco,
            ) in self.variables.get(
                bloco.id,
                {},
            ).items():

                dia, aula = (
                    self._clean_slot(
                        slot_inicio_id
                    )
                    .split("_")
                )

                for offset in range(
                    tamanho
                ):

                    slot_id = (
                        self._slot(
                            dia,
                            int(aula)
                            + offset,
                        )
                    )

                    for prof in profs:

                        ocupacao[
                            prof
                        ][
                            slot_id
                        ].append(
                            var_bloco
                        )

        # ==============================================
        # 2. REUNIÕES COLETIVAS
        # ==============================================
        #
        # reuniao_vars já representa ocupação
        # slot a slot.
        # ==============================================

        if self.reuniao_vars:

            from src.domain.matchers import (
                PlanejamentoMatcher,
            )

            matcher = PlanejamentoMatcher(
                self.base
            )

            planos = {
                p.nome: p
                for p in getattr(
                    self.base,
                    "planejamentos",
                    [],
                )
                or []
            }

            for (
                nome_plan,
                slots_dict,
            ) in self.reuniao_vars.items():

                plan = planos.get(
                    nome_plan
                )

                if not plan:
                    continue

                participantes = {
                    self._norm(
                        x
                    )
                    for x
                    in matcher.filtrar_professores(
                        plan
                    )
                }

                for prof in participantes:

                    if prof in self.INVALIDOS:
                        continue

                    for (
                        slot_id,
                        var_plan,
                    ) in slots_dict.items():

                        ocupacao[
                            prof
                        ][
                            self._clean_slot(
                                slot_id
                            )
                        ].append(
                            var_plan
                        )

        # ==============================================
        # 3. PLANEJAMENTO INDIVIDUAL
        # ==============================================

        for (
            prof,
            slots_dict,
        ) in self.plan_ind_vars.items():

            p = self._norm(
                prof
            )

            if p in self.INVALIDOS:
                continue

            for (
                slot_id,
                var_pi,
            ) in slots_dict.items():

                ocupacao[
                    p
                ][
                    self._clean_slot(
                        slot_id
                    )
                ].append(
                    var_pi
                )

        # ==============================================
        # 4. A DEFINIR
        # ==============================================
        #
        # A DEFINIR passa a ser uma ocupação real
        # da jornada para fins de compactação.
        #
        # Exemplo:
        #
        # MAT MAT ADEF ADEF MAT MAT
        #
        # será enxergado como:
        #
        # 1 1 1 1 1 1
        #
        # e não terá janela.
        # ==============================================

        for (
            prof,
            slots_dict,
        ) in self.a_definir_vars.items():

            p = self._norm(
                prof
            )

            if p in self.INVALIDOS:
                continue

            for (
                slot_id,
                var_adef,
            ) in slots_dict.items():

                ocupacao[
                    p
                ][
                    self._clean_slot(
                        slot_id
                    )
                ].append(
                    var_adef
                )

        return ocupacao

    # ==================================================
    # BUILD
    # ==================================================

    def build(
        self,
    ):

        logging.info(
            "Construindo objetivo de compactação "
            "de horários para professores..."
        )

        grade = self._grade()

        ocupacao = self._ocupacao()

        # ==============================================
        # JANELAS
        # ==============================================

        termos_janela = 0

        for (
            prof,
            slots_prof,
        ) in ocupacao.items():

            for (
                dia,
                aulas,
            ) in grade.items():

                # occ[i] = 1 se o professor está ocupado
                # naquela aula.
                #
                # None significa que não existe qualquer
                # variável capaz de ocupar aquele slot.
                occ = []

                for aula in aulas:

                    vars_slot = (
                        slots_prof.get(
                            self._slot(
                                dia,
                                aula,
                            ),
                            [],
                        )
                    )

                    if not vars_slot:

                        occ.append(
                            None
                        )

                        continue

                    v = (
                        self.model.NewBoolVar(
                            f"occ_"
                            f"{prof}_"
                            f"{dia}_"
                            f"{aula}"
                        )
                    )

                    self.model.AddMaxEquality(
                        v,
                        vars_slot,
                    )

                    occ.append(
                        v
                    )

                # --------------------------------------
                # Janela na posição i:
                #
                # slot vazio
                # +
                # ocupação antes
                # +
                # ocupação depois
                # --------------------------------------

                for i in range(
                    1,
                    len(aulas) - 1,
                ):

                    antes = [
                        v
                        for v in occ[:i]
                        if v is not None
                    ]

                    depois = [
                        v
                        for v in occ[
                            i + 1:
                        ]
                        if v is not None
                    ]

                    if (
                        not antes
                        or not depois
                    ):
                        continue

                    tem_antes = (
                        self.model.NewBoolVar(
                            f"antes_"
                            f"{prof}_"
                            f"{dia}_"
                            f"{aulas[i]}"
                        )
                    )

                    self.model.AddMaxEquality(
                        tem_antes,
                        antes,
                    )

                    tem_depois = (
                        self.model.NewBoolVar(
                            f"depois_"
                            f"{prof}_"
                            f"{dia}_"
                            f"{aulas[i]}"
                        )
                    )

                    self.model.AddMaxEquality(
                        tem_depois,
                        depois,
                    )

                    janela = (
                        self.model.NewBoolVar(
                            f"janela_"
                            f"{prof}_"
                            f"{dia}_"
                            f"{aulas[i]}"
                        )
                    )

                    if occ[i] is None:

                        self.model.Add(
                            janela
                            >=
                            tem_antes
                            + tem_depois
                            - 1
                        )

                    else:

                        self.model.Add(
                            janela
                            >=
                            tem_antes
                            + tem_depois
                            - occ[i]
                            - 1
                        )

                    self.objective_builder.add_term(
                        expression=janela,
                        peso=-self.PESO_JANELA,
                        descricao=(
                            f"JANELA "
                            f"{prof} "
                            f"{dia} "
                            f"Aula {aulas[i]}"
                        ),
                    )

                    termos_janela += 1

        # ==============================================
        # PLANEJAMENTO INDIVIDUAL ISOLADO
        # ==============================================

        termos_isolado = 0

        for (
            prof,
            slots_dict,
        ) in self.plan_ind_vars.items():

            pi = {
                self._clean_slot(
                    k
                ): v
                for (
                    k,
                    v,
                )
                in slots_dict.items()
            }

            for (
                dia,
                aulas,
            ) in grade.items():

                for (
                    i,
                    aula,
                ) in enumerate(
                    aulas
                ):

                    var = pi.get(
                        self._slot(
                            dia,
                            aula,
                        )
                    )

                    if var is None:
                        continue

                    vizinhos = []

                    if (
                        i > 0
                        and aulas[
                            i - 1
                        ]
                        == aula - 1
                    ):

                        v_ant = pi.get(
                            self._slot(
                                dia,
                                aulas[
                                    i - 1
                                ],
                            )
                        )

                        if v_ant is not None:

                            vizinhos.append(
                                v_ant
                            )

                    if (
                        i
                        < len(aulas) - 1
                        and aulas[
                            i + 1
                        ]
                        == aula + 1
                    ):

                        v_prox = pi.get(
                            self._slot(
                                dia,
                                aulas[
                                    i + 1
                                ],
                            )
                        )

                        if v_prox is not None:

                            vizinhos.append(
                                v_prox
                            )

                    isolado = (
                        self.model.NewBoolVar(
                            f"pi_isolado_"
                            f"{prof}_"
                            f"{dia}_"
                            f"{aula}"
                        )
                    )

                    self.model.Add(
                        isolado
                        >=
                        var
                        - sum(
                            vizinhos
                        )
                    )

                    self.objective_builder.add_term(
                        expression=isolado,
                        peso=-self.PESO_PLAN_ISOLADO,
                        descricao=(
                            f"PLAN IND ISOLADO "
                            f"{prof} "
                            f"{dia} "
                            f"Aula {aula}"
                        ),
                    )

                    termos_isolado += 1

        logging.info(
            "Objetivo de compactação de professores "
            f"adicionado: {termos_janela} termos de janela "
            f"(peso {self.PESO_JANELA}) e "
            f"{termos_isolado} termos de planejamento "
            f"isolado (peso {self.PESO_PLAN_ISOLADO})."
        )