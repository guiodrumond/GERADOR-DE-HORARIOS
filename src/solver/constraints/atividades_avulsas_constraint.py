import logging
from collections import defaultdict


class AtividadesAvulsasConstraint:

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
        reuniao_vars=None,
    ):
        self.model = model
        self.variables = variables
        self.base = base
        self.reuniao_vars = reuniao_vars or {}

        self.mapa_professores = (
            self._criar_mapa_professores()
        )

        # ==================================================
        # SAÍDAS DA CONSTRAINT
        # ==================================================
        #
        # atividade_vars:
        #
        # {
        #     indice_atividade: {
        #         "SEG_1": BoolVar,
        #         "SEG_2": BoolVar,
        #         ...
        #     }
        # }
        #
        # Para atividades LIVRES, cada BoolVar representa
        # uma possível posição de INÍCIO da atividade.
        #
        # Exemplo:
        #
        # atividade com 2 aulas
        #
        #     atividade_vars[0]["QUA_3"] = 1
        #
        # significa:
        #
        #     QUA_3
        #     QUA_4
        #
        # As atividades FIXAS não precisam de variável,
        # pois sua posição já vem determinada pela planilha.
        # ==================================================

        self.atividade_vars = {}

        # ==================================================
        # INFORMAÇÕES DAS ATIVIDADES
        # ==================================================
        #
        # {
        #     indice: {
        #         "professor": "...",
        #         "atividade": "...",
        #         "aulas": 2,
        #         "fixa": True/False,
        #         "dia": "QUA" ou None,
        #         "aula_inicial": 3 ou None,
        #         "aula_final": 4 ou None,
        #     }
        # }
        #
        # Será usado posteriormente por:
        #
        # - CargaHorariaConstraint
        # - MaxDiasConstraint
        # - GridBuilder
        # ==================================================

        self.atividade_info = {}

        # ==================================================
        # OCUPAÇÃO POR SLOT
        # ==================================================
        #
        # Para atividades livres:
        #
        # {
        #     "PROFESSOR": {
        #         "SEG_1": [BoolVar, ...],
        #         ...
        #     }
        # }
        #
        # Cada BoolVar da lista indica uma janela que,
        # se escolhida, ocupa aquele slot.
        #
        # Isso simplificará a integração com CH,
        # Max Dias e Grid.
        # ==================================================

        self.atividade_ocupacao_vars = (
            defaultdict(
                lambda: defaultdict(list)
            )
        )

    # ==================================================
    # APOIO
    # ==================================================

    def _norm(
        self,
        valor,
    ):
        if valor is None:
            return ""

        return (
            str(valor)
            .strip()
            .upper()
        )

    def _clean_slot(
        self,
        dia,
        aula,
    ):
        return (
            f"{self._norm(dia)}_"
            f"{int(float(aula))}"
        )

    def _parse_slot_id(
        self,
        slot_id,
    ):
        partes = (
            str(slot_id)
            .strip()
            .split("_")
        )

        if len(partes) != 2:
            raise ValueError(
                f"Slot inválido: {slot_id}"
            )

        return (
            self._norm(
                partes[0]
            ),
            int(
                float(
                    partes[1]
                )
            ),
        )

    def _slot_ids(
        self,
    ):
        return [
            self._clean_slot(
                slot.dia,
                slot.aula,
            )
            for slot
            in self.base.slots
        ]

    def _slots_por_dia(
        self,
    ):
        resultado = defaultdict(set)

        for slot in (
            self.base.slots
        ):
            resultado[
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

        return resultado

    # ==================================================
    # MAPA DE PROFESSORES
    # ==================================================

    def _criar_mapa_professores(
        self,
    ):
        mapa = defaultdict(set)

        for atribuicao in (
            self.base.atribuicoes
        ):
            professor = self._norm(
                atribuicao.professor
            )

            if professor in self.INVALIDOS:
                continue

            chave = (
                self._norm(
                    atribuicao.turma
                ),
                self._norm(
                    atribuicao.especialidade
                ),
            )

            mapa[
                chave
            ].add(
                professor
            )

        return mapa

    def _professores_do_bloco(
        self,
        bloco,
    ):
        professores = set()

        # ----------------------------------------------
        # PROFESSOR DIRETO
        # ----------------------------------------------

        professor_direto = self._norm(
            getattr(
                bloco,
                "professor",
                None,
            )
        )

        if (
            professor_direto
            and professor_direto
            not in self.INVALIDOS
        ):
            professores.add(
                professor_direto
            )

        # ----------------------------------------------
        # COMPONENTES
        # ----------------------------------------------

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

        # ----------------------------------------------
        # TURMAS
        # ----------------------------------------------

        for turma in str(
            bloco.turma
        ).split("+"):

            turma_norm = self._norm(
                turma
            )

            for componente in (
                componentes
            ):
                chave = (
                    turma_norm,
                    self._norm(
                        componente
                    ),
                )

                professores |= (
                    self.mapa_professores.get(
                        chave,
                        set(),
                    )
                )

        return professores

    # ==================================================
    # OCUPAÇÃO DOS BLOCOS DE AULA
    # ==================================================

    def _bloco_ocupa_slot(
        self,
        bloco,
        slot_inicio_id,
        dia_alvo,
        aula_alvo,
    ):
        dia_inicio, aula_inicio = (
            self._parse_slot_id(
                slot_inicio_id
            )
        )

        if (
            dia_inicio
            != self._norm(
                dia_alvo
            )
        ):
            return False

        try:
            tamanho = int(
                float(
                    bloco.tamanho
                )
            )

        except (
            TypeError,
            ValueError,
        ):
            return False

        aula_final = (
            aula_inicio
            + tamanho
            - 1
        )

        return (
            aula_inicio
            <= int(aula_alvo)
            <= aula_final
        )

    def _vars_aula_professor_slot(
        self,
        professor,
        dia,
        aula,
    ):
        """
        Retorna todas as variáveis de blocos de aula
        que podem ocupar determinado slot para o
        professor informado.
        """

        resultado = []

        professor = self._norm(
            professor
        )

        for bloco in (
            self.base.blocos
        ):
            professores = (
                self._professores_do_bloco(
                    bloco
                )
            )

            if (
                professor
                not in professores
            ):
                continue

            for (
                slot_inicio_id,
                var_bloco,
            ) in (
                self.variables.get(
                    bloco.id,
                    {},
                ).items()
            ):
                if self._bloco_ocupa_slot(
                    bloco,
                    slot_inicio_id,
                    dia,
                    aula,
                ):
                    resultado.append(
                        var_bloco
                    )

        return resultado

    # ==================================================
    # INDISPONIBILIDADE
    # ==================================================

    def _mapear_indisponibilidades(
        self,
    ):
        """
        Retorna:

        {
            PROFESSOR: {
                "SEG_1",
                "QUA_4",
                ...
            }
        }
        """

        resultado = defaultdict(set)

        disponibilidade = (
            getattr(
                self.base,
                "disponibilidade",
                None,
            )
            or {}
        )

        for (
            professor,
            slots,
        ) in disponibilidade.items():

            nome = self._norm(
                professor
            )

            if nome in self.INVALIDOS:
                continue

            for slot in (
                slots or []
            ):
                try:

                    if (
                        hasattr(
                            slot,
                            "dia",
                        )
                        and hasattr(
                            slot,
                            "aula",
                        )
                    ):
                        slot_id = (
                            self._clean_slot(
                                slot.dia,
                                slot.aula,
                            )
                        )

                    elif (
                        isinstance(
                            slot,
                            tuple,
                        )
                        and len(
                            slot
                        ) == 2
                    ):
                        slot_id = (
                            self._clean_slot(
                                slot[0],
                                slot[1],
                            )
                        )

                    else:
                        partes = (
                            str(slot)
                            .strip()
                            .replace(
                                " ",
                                "_",
                            )
                            .split("_")
                        )

                        if len(partes) != 2:
                            continue

                        slot_id = (
                            self._clean_slot(
                                partes[0],
                                partes[1],
                            )
                        )

                    resultado[
                        nome
                    ].add(
                        slot_id
                    )

                except (
                    TypeError,
                    ValueError,
                ):
                    logging.warning(
                        f"⚠️ Indisponibilidade "
                        f"inválida para "
                        f"{nome}: {slot}"
                    )

        return resultado

    # ==================================================
    # PA / PV
    # ==================================================

    def _mapear_slots_pa_pv(
        self,
    ):
        """
        Retorna os slots fixos de PA/PV por professor.

        {
            PROFESSOR: {
                "TER_1",
                "TER_2",
                ...
            }
        }
        """

        resultado = defaultdict(set)

        projetos = defaultdict(dict)

        # ----------------------------------------------
        # RESTRIÇÕES PA/PV
        # ----------------------------------------------

        for restricao in (
            self.base.restricoes
        ):
            regra = self._norm(
                restricao.regra
            )

            if not (
                regra.startswith(
                    "PA_"
                )
                or regra.startswith(
                    "PV_"
                )
            ):
                continue

            partes = regra.split(
                "_"
            )

            if len(partes) < 3:
                continue

            tipo = partes[0]

            ano = str(
                partes[1]
            ).strip()

            if ano.endswith(
                ".0"
            ):
                ano = ano[:-2]

            propriedade = "_".join(
                partes[2:]
            )

            projetos[
                (
                    ano,
                    tipo,
                )
            ][
                propriedade
            ] = restricao.valor

        # ----------------------------------------------
        # SLOTS POR ANO
        # ----------------------------------------------

        slots_por_ano = defaultdict(set)

        for (
            ano_tipo,
            props,
        ) in projetos.items():

            ano, _tipo = ano_tipo

            dia = self._norm(
                props.get(
                    "DIA"
                )
            )

            if not dia:
                continue

            try:
                aula_inicial = int(
                    float(
                        props.get(
                            "AULA_INICIAL"
                        )
                    )
                )

                aula_final = int(
                    float(
                        props.get(
                            "AULA_FINAL"
                        )
                    )
                )

            except (
                TypeError,
                ValueError,
            ):
                continue

            for aula in range(
                aula_inicial,
                aula_final + 1,
            ):
                slots_por_ano[
                    ano
                ].add(
                    self._clean_slot(
                        dia,
                        aula,
                    )
                )

        # ----------------------------------------------
        # PROFESSORES
        # ----------------------------------------------

        for professor in (
            self.base.professores
        ):
            nome = self._norm(
                professor.nome
            )

            if nome in self.INVALIDOS:
                continue

            anos_atuacao = getattr(
                professor,
                "anos_atuacao",
                None,
            )

            if anos_atuacao is None:
                continue

            anos_texto = self._norm(
                anos_atuacao
            )

            if anos_texto in self.INVALIDOS:
                continue

            for ano in str(
                anos_atuacao
            ).split(","):

                ano = ano.strip()

                if ano.endswith(
                    ".0"
                ):
                    ano = ano[:-2]

                resultado[
                    nome
                ] |= (
                    slots_por_ano.get(
                        ano,
                        set(),
                    )
                )

        return resultado

    # ==================================================
    # PLANEJAMENTO COLETIVO
    # ==================================================

    def _reunioes_por_professor_slot(
        self,
    ):
        """
        Retorna:

        {
            PROFESSOR: {
                SLOT: [BoolVars de reunião]
            }
        }

        A BoolVar representa ocupação real daquele
        slot pela reunião coletiva.
        """

        resultado = defaultdict(
            lambda: defaultdict(list)
        )

        if not self.reuniao_vars:
            return resultado

        try:
            from src.domain.matchers import (
                PlanejamentoMatcher,
            )

            matcher = (
                PlanejamentoMatcher(
                    self.base
                )
            )

            planos = {
                plan.nome: plan
                for plan
                in (
                    getattr(
                        self.base,
                        "planejamentos",
                        [],
                    )
                    or []
                )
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
                        professor
                    )
                    for professor
                    in matcher.filtrar_professores(
                        plan
                    )
                    if self._norm(
                        professor
                    )
                    not in self.INVALIDOS
                }

                for professor in (
                    participantes
                ):
                    for (
                        slot_id,
                        var_reuniao,
                    ) in (
                        slots_dict.items()
                    ):
                        resultado[
                            professor
                        ][
                            slot_id
                        ].append(
                            var_reuniao
                        )

        except Exception as e:

            logging.error(
                "❌ Erro ao mapear "
                "planejamento coletivo para "
                f"atividades avulsas: {e}"
            )

        return resultado

    # ==================================================
    # ATIVIDADE FIXA
    # ==================================================

    def _build_fixa(
        self,
        indice,
        avulsa,
        indisponibilidades,
        pa_pv,
        reunioes_por_slot,
    ):
        professor = self._norm(
            avulsa.professor
        )

        atividade = str(
            avulsa.atividade
        ).strip()

        dia = self._norm(
            avulsa.dia
        )

        tamanho = int(
            float(
                avulsa.aulas
            )
        )

        aula_inicial = int(
            float(
                avulsa.aula_inicial
            )
        )

        aula_final = (
            aula_inicial
            + tamanho
            - 1
        )

        self.atividade_info[
            indice
        ] = {
            "professor": professor,
            "atividade": atividade,
            "aulas": tamanho,
            "fixa": True,
            "dia": dia,
            "aula_inicial": (
                aula_inicial
            ),
            "aula_final": (
                aula_final
            ),
        }

        # ----------------------------------------------
        # CONFERE SE OS SLOTS EXISTEM
        # ----------------------------------------------

        slots_validos = set(
            self._slot_ids()
        )

        for aula in range(
            aula_inicial,
            aula_final + 1,
        ):
            slot_id = (
                self._clean_slot(
                    dia,
                    aula,
                )
            )

            if (
                slot_id
                not in slots_validos
            ):
                logging.error(
                    f"❌ Atividade fixa "
                    f"'{atividade}' de "
                    f"{professor}: slot "
                    f"{slot_id} não existe "
                    f"na grade."
                )

                continue

        # ----------------------------------------------
        # INDISPONIBILIDADE
        # ----------------------------------------------
        #
        # Atividade fixa é soberana do ponto de vista
        # da modelagem atual, assim como PA/PV.
        #
        # Mas registramos explicitamente o conflito.
        # ----------------------------------------------

        for aula in range(
            aula_inicial,
            aula_final + 1,
        ):
            slot_id = (
                self._clean_slot(
                    dia,
                    aula,
                )
            )

            if (
                slot_id
                in indisponibilidades.get(
                    professor,
                    set(),
                )
            ):
                logging.error(
                    f"❌ ATIVIDADE FIXA x "
                    f"INDISPONIBILIDADE: "
                    f"{professor} está "
                    f"indisponível em "
                    f"{slot_id}, mas possui "
                    f"atividade fixa "
                    f"'{atividade}'."
                )

        # ----------------------------------------------
        # CONFLITO COM PA/PV
        # ----------------------------------------------

        for aula in range(
            aula_inicial,
            aula_final + 1,
        ):
            slot_id = (
                self._clean_slot(
                    dia,
                    aula,
                )
            )

            if (
                slot_id
                in pa_pv.get(
                    professor,
                    set(),
                )
            ):
                logging.error(
                    f"❌ ATIVIDADE FIXA x "
                    f"PA/PV: "
                    f"{professor}, "
                    f"'{atividade}', "
                    f"slot {slot_id}."
                )

        # ----------------------------------------------
        # BLOQUEIA AULAS DO PROFESSOR
        # ----------------------------------------------

        total_aulas_bloqueadas = 0

        for aula in range(
            aula_inicial,
            aula_final + 1,
        ):
            vars_aula = (
                self._vars_aula_professor_slot(
                    professor,
                    dia,
                    aula,
                )
            )

            for var_aula in (
                vars_aula
            ):
                self.model.Add(
                    var_aula == 0
                )

            total_aulas_bloqueadas += (
                len(
                    vars_aula
                )
            )

        # ----------------------------------------------
        # BLOQUEIA PLANEJAMENTO COLETIVO
        # ----------------------------------------------

        total_reunioes_bloqueadas = 0

        for aula in range(
            aula_inicial,
            aula_final + 1,
        ):
            slot_id = (
                self._clean_slot(
                    dia,
                    aula,
                )
            )

            for var_reuniao in (
                reunioes_por_slot[
                    professor
                ].get(
                    slot_id,
                    [],
                )
            ):
                self.model.Add(
                    var_reuniao == 0
                )

                total_reunioes_bloqueadas += 1

        logging.info(
            f"📌 Atividade fixa: "
            f"{professor}, "
            f"'{atividade}', "
            f"{dia}_{aula_inicial}"
            f"-{aula_final}, "
            f"{total_aulas_bloqueadas} "
            f"posições de aulas bloqueadas, "
            f"{total_reunioes_bloqueadas} "
            f"posições de planejamento bloqueadas."
        )

    # ==================================================
    # ATIVIDADE LIVRE
    # ==================================================

    def _build_livre(
        self,
        indice,
        avulsa,
        indisponibilidades,
        pa_pv,
        reunioes_por_slot,
    ):
        professor = self._norm(
            avulsa.professor
        )

        atividade = str(
            avulsa.atividade
        ).strip()

        tamanho = int(
            float(
                avulsa.aulas
            )
        )

        self.atividade_info[
            indice
        ] = {
            "professor": professor,
            "atividade": atividade,
            "aulas": tamanho,
            "fixa": False,
            "dia": None,
            "aula_inicial": None,
            "aula_final": None,
        }

        slots_por_dia = (
            self._slots_por_dia()
        )

        indisponiveis_prof = (
            indisponibilidades.get(
                professor,
                set(),
            )
        )

        pa_pv_prof = (
            pa_pv.get(
                professor,
                set(),
            )
        )

        vars_inicio = {}

        janelas_totais = 0
        janelas_indisponiveis = 0
        janelas_pa_pv = 0

        # ----------------------------------------------
        # POSSÍVEIS JANELAS
        # ----------------------------------------------

        for (
            dia,
            aulas,
        ) in slots_por_dia.items():

            aulas_ord = sorted(
                aulas
            )

            for i in range(
                len(
                    aulas_ord
                )
                - tamanho
                + 1
            ):
                janela = (
                    aulas_ord[
                        i:
                        i + tamanho
                    ]
                )

                # --------------------------------------
                # CONTINUIDADE
                # --------------------------------------

                if (
                    janela
                    != list(
                        range(
                            janela[0],
                            janela[0]
                            + tamanho,
                        )
                    )
                ):
                    continue

                janelas_totais += 1

                aula_inicial = (
                    janela[0]
                )

                slot_inicio = (
                    self._clean_slot(
                        dia,
                        aula_inicial,
                    )
                )

                var = (
                    self.model.NewBoolVar(
                        f"ativ_"
                        f"{indice}_"
                        f"{professor}_"
                        f"{dia}_"
                        f"{aula_inicial}"
                    )
                )

                vars_inicio[
                    slot_inicio
                ] = var

                slots_janela = [
                    self._clean_slot(
                        dia,
                        aula,
                    )
                    for aula
                    in janela
                ]

                # ======================================
                # 1. INDISPONIBILIDADE
                # ======================================

                if any(
                    slot_id
                    in indisponiveis_prof
                    for slot_id
                    in slots_janela
                ):
                    self.model.Add(
                        var == 0
                    )

                    janelas_indisponiveis += 1

                # ======================================
                # 2. PA/PV
                # ======================================

                if any(
                    slot_id
                    in pa_pv_prof
                    for slot_id
                    in slots_janela
                ):
                    self.model.Add(
                        var == 0
                    )

                    janelas_pa_pv += 1

                # ======================================
                # 3. AULAS DO PROFESSOR
                # ======================================

                vars_aula = []

                for aula in (
                    janela
                ):
                    vars_aula.extend(
                        self._vars_aula_professor_slot(
                            professor,
                            dia,
                            aula,
                        )
                    )

                # Remove referências repetidas.
                vars_aula = list(
                    dict.fromkeys(
                        vars_aula
                    )
                )

                for var_aula in (
                    vars_aula
                ):
                    self.model.AddBoolOr(
                        [
                            var.Not(),
                            var_aula.Not(),
                        ]
                    )

                # ======================================
                # 4. PLANEJAMENTO COLETIVO
                # ======================================

                for slot_id in (
                    slots_janela
                ):
                    for var_reuniao in (
                        reunioes_por_slot[
                            professor
                        ].get(
                            slot_id,
                            [],
                        )
                    ):
                        self.model.AddBoolOr(
                            [
                                var.Not(),
                                var_reuniao.Not(),
                            ]
                        )

                # ======================================
                # 5. MAPA DE OCUPAÇÃO
                # ======================================
                #
                # A mesma var de início entra em todos
                # os slots que aquela janela ocuparia.
                # ======================================

                for slot_id in (
                    slots_janela
                ):
                    self.atividade_ocupacao_vars[
                        professor
                    ][
                        slot_id
                    ].append(
                        var
                    )

        if not vars_inicio:

            raise ValueError(
                f"Nenhuma janela de "
                f"{tamanho} aula(s) foi "
                f"criada para a atividade "
                f"'{atividade}' de "
                f"{professor}."
            )

        # ----------------------------------------------
        # EXATAMENTE UMA JANELA
        # ----------------------------------------------

        self.model.Add(
            sum(
                vars_inicio.values()
            )
            == 1
        )

        self.atividade_vars[
            indice
        ] = vars_inicio

        logging.info(
            f"🧩 Atividade livre: "
            f"{professor}, "
            f"'{atividade}', "
            f"{tamanho} aula(s), "
            f"{len(vars_inicio)} "
            f"janelas candidatas, "
            f"{janelas_indisponiveis} "
            f"bloqueadas por "
            f"indisponibilidade, "
            f"{janelas_pa_pv} "
            f"bloqueadas por PA/PV."
        )

    # ==================================================
    # CONFLITO ENTRE ATIVIDADES AVULSAS
    # ==================================================

    def _bloquear_conflitos_entre_avulsas(
        self,
    ):
        """
        Impede que duas atividades avulsas do mesmo
        professor ocupem o mesmo slot.

        Trata:

        - livre x livre;
        - livre x fixa.

        Fixa x fixa é auditada separadamente.
        """

        # ----------------------------------------------
        # FIXAS POR PROFESSOR/SLOT
        # ----------------------------------------------

        slots_fixos = defaultdict(set)

        for (
            indice,
            info,
        ) in self.atividade_info.items():

            if not info[
                "fixa"
            ]:
                continue

            professor = info[
                "professor"
            ]

            dia = info[
                "dia"
            ]

            aula_inicial = info[
                "aula_inicial"
            ]

            aula_final = info[
                "aula_final"
            ]

            for aula in range(
                aula_inicial,
                aula_final + 1,
            ):
                slot_id = (
                    self._clean_slot(
                        dia,
                        aula,
                    )
                )

                if (
                    slot_id
                    in slots_fixos[
                        professor
                    ]
                ):
                    logging.error(
                        f"❌ DUAS ATIVIDADES FIXAS "
                        f"ocupam {professor} em "
                        f"{slot_id}."
                    )

                slots_fixos[
                    professor
                ].add(
                    slot_id
                )

        # ----------------------------------------------
        # LIVRES NÃO PODEM CAIR SOBRE FIXAS
        # ----------------------------------------------

        for (
            professor,
            slots_dict,
        ) in (
            self.atividade_ocupacao_vars
            .items()
        ):

            for (
                slot_id,
                vars_ocupacao,
            ) in slots_dict.items():

                if (
                    slot_id
                    in slots_fixos.get(
                        professor,
                        set(),
                    )
                ):
                    for var in (
                        vars_ocupacao
                    ):
                        self.model.Add(
                            var == 0
                        )

        # ----------------------------------------------
        # LIVRE X LIVRE
        # ----------------------------------------------
        #
        # Em cada slot, no máximo uma janela de
        # atividade livre do professor pode ocupá-lo.
        # ----------------------------------------------

        total_restricoes = 0

        for (
            professor,
            slots_dict,
        ) in (
            self.atividade_ocupacao_vars
            .items()
        ):

            for (
                slot_id,
                vars_ocupacao,
            ) in slots_dict.items():

                vars_unicas = list(
                    dict.fromkeys(
                        vars_ocupacao
                    )
                )

                if len(
                    vars_unicas
                ) <= 1:
                    continue

                self.model.Add(
                    sum(
                        vars_unicas
                    )
                    <= 1
                )

                total_restricoes += 1

        if total_restricoes:

            logging.info(
                f"🔒 Conflitos entre "
                f"atividades avulsas: "
                f"{total_restricoes} "
                f"restrições por slot."
            )

    # ==================================================
    # BUILD
    # ==================================================

    def build(
        self,
    ):
        logging.info(
            "\n"
            + "=" * 60
        )

        logging.info(
            "🛠️ ATIVIDADES AVULSAS"
        )

        logging.info(
            "=" * 60
        )

        atividades = (
            getattr(
                self.base,
                "atividades_avulsas",
                None,
            )
            or []
        )

        if not atividades:

            logging.warning(
                "⚠️ Nenhuma atividade "
                "avulsa foi carregada "
                "da base."
            )

            logging.info(
                "=" * 60
                + "\n"
            )

            return 0

        indisponibilidades = (
            self._mapear_indisponibilidades()
        )

        pa_pv = (
            self._mapear_slots_pa_pv()
        )

        reunioes_por_slot = (
            self._reunioes_por_professor_slot()
        )

        fixas = 0
        livres = 0
        invalidas = 0

        # ==================================================
        # ATIVIDADES
        # ==================================================

        for (
            indice,
            avulsa,
        ) in enumerate(
            atividades
        ):
            professor = self._norm(
                getattr(
                    avulsa,
                    "professor",
                    None,
                )
            )

            atividade = str(
                getattr(
                    avulsa,
                    "atividade",
                    "",
                )
                or ""
            ).strip()

            # ------------------------------------------
            # PROFESSOR
            # ------------------------------------------

            if (
                professor
                in self.INVALIDOS
            ):
                invalidas += 1

                logging.error(
                    f"❌ Professor inválido na "
                    f"atividade avulsa "
                    f"'{atividade}'."
                )

                continue

            # ------------------------------------------
            # NOME DA ATIVIDADE
            # ------------------------------------------

            if not atividade:
                invalidas += 1

                logging.error(
                    f"❌ Atividade sem nome para "
                    f"{professor}."
                )

                continue

            # ------------------------------------------
            # DURAÇÃO
            # ------------------------------------------

            try:
                tamanho = int(
                    float(
                        avulsa.aulas
                    )
                )

            except (
                TypeError,
                ValueError,
            ):
                invalidas += 1

                logging.error(
                    f"❌ Número de aulas "
                    f"inválido em "
                    f"'{atividade}' de "
                    f"{professor}."
                )

                continue

            if tamanho <= 0:
                invalidas += 1

                logging.error(
                    f"❌ Número de aulas "
                    f"inválido em "
                    f"'{atividade}' de "
                    f"{professor}: "
                    f"{tamanho}."
                )

                continue

            # ------------------------------------------
            # DURAÇÃO MAIOR QUE O DIA
            # ------------------------------------------

            max_aulas_dia = max(
                (
                    len(
                        aulas
                    )
                    for aulas
                    in (
                        self._slots_por_dia()
                        .values()
                    )
                ),
                default=0,
            )

            if (
                tamanho
                > max_aulas_dia
            ):
                invalidas += 1

                logging.error(
                    f"❌ Atividade "
                    f"'{atividade}' de "
                    f"{professor} possui "
                    f"{tamanho} aulas, mas "
                    f"o maior dia possui "
                    f"{max_aulas_dia} slots."
                )

                continue

            # ------------------------------------------
            # FIXA OU LIVRE
            # ------------------------------------------

            if getattr(
                avulsa,
                "fixa",
                False,
            ):

                try:
                    self._build_fixa(
                        indice=indice,
                        avulsa=avulsa,
                        indisponibilidades=(
                            indisponibilidades
                        ),
                        pa_pv=pa_pv,
                        reunioes_por_slot=(
                            reunioes_por_slot
                        ),
                    )

                    fixas += 1

                except Exception:

                    invalidas += 1

                    logging.exception(
                        f"❌ Erro ao construir "
                        f"atividade fixa "
                        f"'{atividade}' de "
                        f"{professor}."
                    )

            else:

                try:
                    self._build_livre(
                        indice=indice,
                        avulsa=avulsa,
                        indisponibilidades=(
                            indisponibilidades
                        ),
                        pa_pv=pa_pv,
                        reunioes_por_slot=(
                            reunioes_por_slot
                        ),
                    )

                    livres += 1

                except Exception:

                    invalidas += 1

                    logging.exception(
                        f"❌ Erro ao construir "
                        f"atividade livre "
                        f"'{atividade}' de "
                        f"{professor}."
                    )

        # ==================================================
        # CONFLITOS ENTRE AVULSAS
        # ==================================================

        self._bloquear_conflitos_entre_avulsas()

        # ==================================================
        # RESUMO
        # ==================================================

        logging.info(
            f"✅ Atividades avulsas "
            f"construídas: "
            f"{fixas} fixa(s), "
            f"{livres} livre(s), "
            f"{invalidas} inválida(s)."
        )

        logging.info(
            f"🧩 Atividades livres "
            f"com variáveis: "
            f"{len(self.atividade_vars)}."
        )

        logging.info(
            "=" * 60
            + "\n"
        )

        return (
            fixas
            + livres
        )