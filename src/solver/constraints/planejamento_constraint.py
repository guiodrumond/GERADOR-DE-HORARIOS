import logging
from collections import defaultdict

from src.domain.matchers import PlanejamentoMatcher


class PlanejamentoConstraint:
    INVALIDOS = {
        "NONE",
        "NAN",
        "",
        "A DEFINIR",
    }

    def __init__(
        self,
        model,
        variables,
        base,
        atribuicoes_map,
    ):
        self.model = model
        self.variables = variables
        self.base = base
        self.atribuicoes_map = atribuicoes_map

        self.matcher = PlanejamentoMatcher(
            base
        )

        self.reuniao_vars = {}
        self.mapa_professores = {}
        self.participantes_por_plano = {}
        self.grupo_por_plano = {}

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
            else str(valor)
            .strip()
            .upper()
        )

    def _norm_ano(
        self,
        valor,
    ):
        ano = str(
            valor
        ).strip()

        return (
            ano[:-2]
            if ano.endswith(".0")
            else ano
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

    def _criar_mapa_professores(
        self,
    ):
        mapa = defaultdict(
            set
        )

        for atribuicao in (
            self.base.atribuicoes
        ):
            prof = self._norm(
                atribuicao.professor
            )

            if prof in self.INVALIDOS:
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
                prof
            )

        return mapa

    def _professores_do_bloco(
        self,
        bloco,
    ):
        professores = set()

        componentes = (
            bloco.componentes
            if isinstance(
                bloco.componentes,
                list,
            )
            else [
                bloco.componentes
            ]
        )

        turmas = str(
            bloco.turma
        ).split("+")

        for turma in turmas:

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

    def _parse_slot_id(
        self,
        slot_id,
    ):
        partes = str(
            slot_id
        ).split("_")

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

    def _bloco_ocupa_slot(
        self,
        bloco,
        slot_inicio_id,
        slot_alvo_id,
    ):
        dia_inicio, aula_inicio = (
            self._parse_slot_id(
                slot_inicio_id
            )
        )

        dia_alvo, aula_alvo = (
            self._parse_slot_id(
                slot_alvo_id
            )
        )

        if (
            dia_inicio
            != dia_alvo
        ):
            return False

        aula_final = (
            aula_inicio
            + int(
                bloco.tamanho
            )
            - 1
        )

        return (
            aula_inicio
            <= aula_alvo
            <= aula_final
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
                "QUA_5",
                ...
            }
        }

        Nenhuma reunião coletiva pode ocupar
        indisponibilidade de QUALQUER participante.
        """

        resultado = defaultdict(
            set
        )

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
                            str(
                                slot
                            )
                            .strip()
                            .replace(
                                " ",
                                "_",
                            )
                            .split("_")
                        )

                        if len(
                            partes
                        ) != 2:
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
    # SLOTS FANTASMAS
    # PA / PV / ATIVIDADES AVULSAS
    # ==================================================

    def _mapear_slots_fantasmas(
        self,
    ):
        """
        Retorna:

        {
            PROFESSOR: {
                "QUA_1",
                "QUA_2",
                ...
            }
        }

        Slots ocupados por:
            PA
            PV
            atividades avulsas

        Nenhuma reunião coletiva pode ocupá-los.
        """

        fantasmas = defaultdict(
            set
        )

        # ----------------------------------------------
        # 1. ATIVIDADES AVULSAS
        # ----------------------------------------------

        for ativ in (
            getattr(
                self.base,
                "atividades_avulsas",
                [],
            )
            or []
        ):
            p_nome = self._norm(
                ativ.professor
            )

            if p_nome in self.INVALIDOS:
                continue

            try:
                a_ini = int(
                    float(
                        ativ.aula_inicial
                    )
                )

                a_fim = int(
                    float(
                        ativ.aula_final
                    )
                )

            except (
                TypeError,
                ValueError,
            ):
                continue

            for a in range(
                a_ini,
                a_fim + 1,
            ):
                fantasmas[
                    p_nome
                ].add(
                    self._clean_slot(
                        ativ.dia,
                        a,
                    )
                )

        # ----------------------------------------------
        # 2. PA / PV
        # ----------------------------------------------

        projetos = defaultdict(
            dict
        )

        for rest in (
            self.base.restricoes
        ):
            regra = self._norm(
                rest.regra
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

            if len(
                partes
            ) < 3:
                continue

            tipo = partes[0]

            ano = self._norm_ano(
                partes[1]
            )

            prop = "_".join(
                partes[2:]
            )

            projetos[
                (
                    ano,
                    tipo,
                )
            ][
                prop
            ] = rest.valor

        slots_por_ano = defaultdict(
            set
        )

        for (
            ano,
            tipo,
        ), props in (
            projetos.items()
        ):
            dia = self._norm(
                props.get(
                    "DIA"
                )
            )

            if not dia:
                continue

            try:
                a_ini = int(
                    float(
                        props.get(
                            "AULA_INICIAL"
                        )
                    )
                )

                a_fim = int(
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
                logging.warning(
                    f"⚠️ {tipo} do "
                    f"{ano}º ano sem "
                    f"AULA_INICIAL/AULA_FINAL "
                    f"válidas."
                )

                continue

            for a in range(
                a_ini,
                a_fim + 1,
            ):
                slots_por_ano[
                    ano
                ].add(
                    self._clean_slot(
                        dia,
                        a,
                    )
                )

        for prof in (
            self.base.professores
        ):
            p_nome = self._norm(
                prof.nome
            )

            if p_nome in self.INVALIDOS:
                continue

            anos = self._norm(
                prof.anos_atuacao
            )

            if anos in self.INVALIDOS:
                continue

            for ano in str(
                prof.anos_atuacao
            ).split(","):

                fantasmas[
                    p_nome
                ] |= (
                    slots_por_ano.get(
                        self._norm_ano(
                            ano
                        ),
                        set(),
                    )
                )

        return fantasmas

    # ==================================================
    # BUILD
    # ==================================================

    def build(
        self,
    ):
        self.mapa_professores = (
            self._criar_mapa_professores()
        )

        slots_fantasmas = (
            self._mapear_slots_fantasmas()
        )

        indisponibilidades = (
            self._mapear_indisponibilidades()
        )

        # ----------------------------------------------
        # PROFESSORES POR BLOCO
        # ----------------------------------------------

        professores_por_bloco = {
            bloco.id: (
                self._professores_do_bloco(
                    bloco
                )
            )
            for bloco
            in self.base.blocos
        }

        # ----------------------------------------------
        # AULAS POR DIA
        # ----------------------------------------------

        dias_slots = defaultdict(
            set
        )

        for slot in (
            self.base.slots
        ):
            dias_slots[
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

        slot_ids = (
            self._slot_ids()
        )

        total_bloqueadas_fixos = 0
        total_bloqueadas_indisp = 0

        # ==================================================
        # CADA PLANEJAMENTO
        # ==================================================

        for plan in (
            self.base.planejamentos
        ):
            participantes = {
                self._norm(
                    p
                )
                for p in (
                    self.matcher
                    .filtrar_professores(
                        plan
                    )
                )
                if self._norm(
                    p
                )
                not in self.INVALIDOS
            }

            if not participantes:
                continue

            self.participantes_por_plano[
                plan.nome
            ] = participantes

            self.grupo_por_plano[
                plan.nome
            ] = self._norm(
                getattr(
                    plan,
                    "grupo",
                    None,
                )
            )

            self.reuniao_vars[
                plan.nome
            ] = {}

            # ==========================================
            # BLOQUEIOS DO PLANO
            # ==========================================

            fantasmas_do_plano = set()

            indisponiveis_do_plano = set()

            for participante in (
                participantes
            ):
                fantasmas_do_plano |= (
                    slots_fantasmas.get(
                        participante,
                        set(),
                    )
                )

                indisponiveis_do_plano |= (
                    indisponibilidades.get(
                        participante,
                        set(),
                    )
                )

            tamanho = int(
                float(
                    plan.tamanho
                )
            )

            window_vars = []

            janelas_livres = 0

            slot_to_windows = {
                s: []
                for s
                in slot_ids
            }

            # ==========================================
            # JANELAS CONTÍNUAS
            # ==========================================

            for (
                dia,
                aulas,
            ) in dias_slots.items():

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

                    w_var = (
                        self.model.NewBoolVar(
                            f"plan_"
                            f"{plan.nome}_"
                            f"{dia}_"
                            f"aulas_"
                            f"{janela[0]}_"
                            f"to_"
                            f"{janela[-1]}"
                        )
                    )

                    window_vars.append(
                        w_var
                    )

                    slots_janela = {
                        self._clean_slot(
                            dia,
                            a,
                        )
                        for a
                        in janela
                    }

                    # ==================================
                    # 0A. PA/PV/AVULSAS
                    # ==================================

                    colisao_fixos = bool(
                        slots_janela
                        & fantasmas_do_plano
                    )

                    # ==================================
                    # 0B. INDISPONIBILIDADE
                    # ==================================

                    colisao_indisp = bool(
                        slots_janela
                        & indisponiveis_do_plano
                    )

                    if (
                        colisao_fixos
                        or colisao_indisp
                    ):
                        self.model.Add(
                            w_var == 0
                        )

                        if colisao_fixos:
                            total_bloqueadas_fixos += 1

                        if colisao_indisp:
                            total_bloqueadas_indisp += 1

                    else:
                        janelas_livres += 1

                    # ==================================
                    # COBERTURA DA JANELA
                    # ==================================

                    for a in (
                        janela
                    ):
                        s_id = (
                            self._clean_slot(
                                dia,
                                a,
                            )
                        )

                        if (
                            s_id
                            in slot_to_windows
                        ):
                            slot_to_windows[
                                s_id
                            ].append(
                                w_var
                            )

            if not window_vars:
                continue

            if janelas_livres == 0:

                logging.error(
                    f"❌ {plan.nome}: "
                    f"todas as janelas "
                    f"colidem com PA/PV, "
                    f"atividades avulsas "
                    f"ou indisponibilidade "
                    f"dos convocados. "
                    f"O modelo ficará "
                    f"INFEASIBLE."
                )

            # ==========================================
            # 1. EXATAMENTE UMA JANELA
            # ==========================================

            self.model.Add(
                sum(
                    window_vars
                )
                == 1
            )

            # ==========================================
            # 2. ATIVAÇÃO POR SLOT
            # ==========================================

            for slot_id in (
                slot_ids
            ):
                slot_active = (
                    self.model.NewBoolVar(
                        f"plan_active_"
                        f"{plan.nome}_"
                        f"{slot_id}"
                    )
                )

                self.reuniao_vars[
                    plan.nome
                ][
                    slot_id
                ] = slot_active

                cobertura = (
                    slot_to_windows.get(
                        slot_id,
                        [],
                    )
                )

                if cobertura:

                    self.model.Add(
                        slot_active
                        == sum(
                            cobertura
                        )
                    )

                else:

                    self.model.Add(
                        slot_active == 0
                    )

            # ==========================================
            # 3. CONVOCADOS NÃO PODEM TER AULA
            # ==========================================

            blocos_envolvidos = [
                bloco
                for bloco
                in self.base.blocos
                if not (
                    professores_por_bloco[
                        bloco.id
                    ].isdisjoint(
                        participantes
                    )
                )
            ]

            for slot_id in (
                slot_ids
            ):
                aulas = []

                for bloco in (
                    blocos_envolvidos
                ):
                    for (
                        slot_inicio_id,
                        var_bloco,
                    ) in (
                        self.variables.get(
                            bloco.id,
                            {},
                        ).items()
                    ):
                        if (
                            self._bloco_ocupa_slot(
                                bloco,
                                slot_inicio_id,
                                slot_id,
                            )
                        ):
                            aulas.append(
                                var_bloco
                            )

                if aulas:

                    self.model.Add(
                        sum(
                            aulas
                        )
                        == 0
                    ).OnlyEnforceIf(
                        self.reuniao_vars[
                            plan.nome
                        ][
                            slot_id
                        ]
                    )

        # ==================================================
        # LOG DOS BLOQUEIOS
        # ==================================================

        logging.info(
            f"🛡️ Reuniões coletivas: "
            f"{total_bloqueadas_fixos} "
            f"janelas bloqueadas por "
            f"colisão com PA/PV/"
            f"atividades avulsas."
        )

        logging.info(
            f"🔒 Reuniões coletivas: "
            f"{total_bloqueadas_indisp} "
            f"janelas bloqueadas por "
            f"indisponibilidade dos "
            f"participantes."
        )

        # ==================================================
        # 4. NÃO SOBREPOSIÇÃO
        # ==================================================

        self._aplicar_nao_sobreposicao(
            slot_ids
        )

    # ==================================================
    # REGRA 4
    # NÃO SOBREPOSIÇÃO
    # ==================================================

    def _aplicar_nao_sobreposicao(
        self,
        slot_ids,
    ):
        # ==============================================
        # 4A. MESMO GRUPO NÃO COINCIDE
        # ==============================================

        reunioes_por_grupo = defaultdict(
            list
        )

        for (
            nome,
            grupo,
        ) in (
            self.grupo_por_plano.items()
        ):
            if grupo:

                reunioes_por_grupo[
                    grupo
                ].append(
                    nome
                )

        for (
            grupo,
            nomes,
        ) in (
            reunioes_por_grupo.items()
        ):
            if len(
                nomes
            ) < 2:
                continue

            for slot_id in (
                slot_ids
            ):
                self.model.Add(
                    sum(
                        self.reuniao_vars[
                            n
                        ][
                            slot_id
                        ]
                        for n
                        in nomes
                    )
                    <= 1
                )

        # ==============================================
        # 4B. MESMO PROFESSOR NÃO PODE ESTAR EM
        #     DUAS REUNIÕES SIMULTÂNEAS
        # ==============================================

        reunioes_por_professor = (
            defaultdict(
                list
            )
        )

        for (
            nome,
            participantes,
        ) in (
            self
            .participantes_por_plano
            .items()
        ):
            for prof in (
                participantes
            ):
                reunioes_por_professor[
                    prof
                ].append(
                    nome
                )

        professores_multiplos = 0

        for (
            prof,
            nomes,
        ) in (
            reunioes_por_professor.items()
        ):
            if len(
                nomes
            ) < 2:
                continue

            professores_multiplos += 1

            for slot_id in (
                slot_ids
            ):
                self.model.Add(
                    sum(
                        self.reuniao_vars[
                            n
                        ][
                            slot_id
                        ]
                        for n
                        in nomes
                    )
                    <= 1
                )

        # ==============================================
        # LOG
        # ==============================================

        logging.info(
            "🔗 Regra de sobreposição "
            "de planejamentos:"
        )

        for (
            grupo,
            nomes,
        ) in sorted(
            reunioes_por_grupo.items()
        ):
            logging.info(
                f" Grupo {grupo}: "
                f"{len(nomes)} reuniões "
                f"({len(nomes) * 2} "
                f"slots exigidos), "
                f"{', '.join(nomes)}"
            )

        sem_grupo = [
            nome
            for (
                nome,
                grupo,
            )
            in self
            .grupo_por_plano
            .items()
            if not grupo
        ]

        if sem_grupo:

            logging.warning(
                f"⚠️ Sem grupo: "
                f"{', '.join(sem_grupo)}"
            )

        logging.info(
            f" Professores em mais "
            f"de uma reunião "
            f"(travados entre si): "
            f"{professores_multiplos}"
        )