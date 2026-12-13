import logging
from collections import defaultdict

from src.domain.matchers import PlanejamentoMatcher


class CargaHorariaConstraint:
    """
    FECHAMENTO FLEXÍVEL DA CARGA HORÁRIA DOCENTE

    Regra:

        A_DEFINIR_ALVO =
            CH
            - AULAS
            - PA/PV
            - ATIVIDADES AVULSAS
            - PLANEJAMENTO COLETIVO

    A carga horária contratual funciona como TETO.

    A DEFINIR:
        - representa a parcela restante da CH;
        - ocupa slots reais da grade;
        - não pode ultrapassar A_DEFINIR_ALVO;
        - não precisa ser integralmente alocado se não houver
          espaço disponível no turno;
        - não pode sobrepor aulas, PA/PV, atividades avulsas,
          planejamento coletivo ou indisponibilidade.

    PA/PV E ATIVIDADES AVULSAS:
        - são ocupações fixas;
        - consomem CH;
        - bloqueiam o professor no slot;
        - nenhuma aula pode se sobrepor;
        - nenhum planejamento coletivo pode se sobrepor;
        - nenhum A DEFINIR pode se sobrepor.

    INDISPONIBILIDADE:
        - bloqueia o professor;
        - impede A DEFINIR;
        - NÃO consome CH.

    Esta classe NÃO trata:
        - planejamento individual;
        - contraturno como variável explícita.

    TOTAL A DEFINIR:
        Para evitar milhares de termos no objetivo, cada professor
        recebe uma única IntVar:

            total_adef_professor

        com:

            total_adef_professor
            ==
            sum(a_definir_vars[professor].values())

        Essa variável poderá ser usada diretamente no objetivo.

    Saídas:

        self.a_definir_vars = {
            PROFESSOR: {
                "SEG_1": BoolVar,
                ...
            }
        }

        self.a_definir_total_vars = {
            PROFESSOR: IntVar
        }

        self.a_definir_alvo = {
            PROFESSOR: int
        }

        self.carga_base_por_professor = {
            PROFESSOR: {
                "ch": int,
                "aulas": int,
                "fixos": int,
                "coletivos": int,
                "adef_alvo": int
            }
        }
    """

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

        self.reuniao_vars = (
            reuniao_vars or {}
        )

        self.a_definir_vars = {}

        # Uma única IntVar por professor:
        # soma de todos os A DEFINIR alocados.
        self.a_definir_total_vars = {}

        # Teto de A DEFINIR calculado pela CH.
        self.a_definir_alvo = {}

        self.carga_base_por_professor = {}

        self.mapa_professores = (
            self._criar_mapa_professores()
        )

        self.matcher = (
            PlanejamentoMatcher(
                self.base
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

    def _norm_ano(
        self,
        valor,
    ):
        ano = str(
            valor
        ).strip()

        if ano.endswith(
            ".0"
        ):
            ano = ano[:-2]

        return ano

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
            dia, aula = str(
                slot_str
            ).split("_")

            return self._slot(
                dia,
                aula,
            )

        except (
            ValueError,
            TypeError,
        ):
            return self._norm(
                slot_str
            )

    def _slot_ids(
        self,
    ):
        return [
            self._slot(
                slot.dia,
                slot.aula,
            )
            for slot
            in self.base.slots
        ]

    # ==================================================
    # MAPA
    # (TURMA, COMPONENTE) -> PROFESSORES
    # ==================================================

    def _criar_mapa_professores(
        self,
    ):
        mapa = defaultdict(
            set
        )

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

    def _profs_do_bloco(
        self,
        bloco,
    ):
        professores = set()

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
            professores.add(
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
    # CARGA FIXA DE AULAS
    # ==================================================

    def _carga_aulas_por_professor(
        self,
    ):
        """
        Soma o tamanho dos blocos obrigatórios
        atribuídos a cada professor.
        """

        carga = defaultdict(
            int
        )

        for bloco in (
            self.base.blocos
        ):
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
                continue

            for professor in (
                self._profs_do_bloco(
                    bloco
                )
            ):
                carga[
                    professor
                ] += tamanho

        return carga

    # ==================================================
    # OCUPAÇÃO DAS AULAS POR SLOT
    # ==================================================

    def _aulas_por_professor_slot(
        self,
    ):
        """
        Retorna:

        {
            PROF: {
                SLOT: [
                    BoolVars de blocos que
                    ocupam esse slot
                ]
            }
        }

        A variável do bloco representa o início.
        A ocupação é projetada pelo tamanho.
        """

        resultado = defaultdict(
            lambda: defaultdict(
                list
            )
        )

        for bloco in (
            self.base.blocos
        ):
            professores = (
                self._profs_do_bloco(
                    bloco
                )
            )

            if not professores:
                continue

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
                continue

            for (
                slot_inicio,
                var_bloco,
            ) in self.variables.get(
                bloco.id,
                {},
            ).items():

                dia, aula_inicio = (
                    self._clean_slot(
                        slot_inicio
                    )
                    .split("_")
                )

                aula_inicio = int(
                    aula_inicio
                )

                for offset in range(
                    tamanho
                ):
                    slot_ocupado = (
                        self._slot(
                            dia,
                            aula_inicio
                            + offset,
                        )
                    )

                    for professor in (
                        professores
                    ):
                        resultado[
                            professor
                        ][
                            slot_ocupado
                        ].append(
                            var_bloco
                        )

        return resultado

    # ==================================================
    # PA / PV E ATIVIDADES AVULSAS
    # ==================================================

    def _slots_fixos_por_professor(
        self,
    ):
        """
        Retorna slots que:

        - são obrigatórios;
        - consomem CH;
        - bloqueiam o professor.

        Inclui:
            PA
            PV
            atividades avulsas

        Usa set() para evitar dupla contagem.
        """

        fixos = defaultdict(
            set
        )

        # ----------------------------------------------
        # ATIVIDADES AVULSAS
        # ----------------------------------------------

        for atividade in getattr(
            self.base,
            "atividades_avulsas",
            [],
        ) or []:

            professor = self._norm(
                atividade.professor
            )

            if professor in self.INVALIDOS:
                continue

            try:
                aula_inicial = int(
                    float(
                        atividade.aula_inicial
                    )
                )

                aula_final = int(
                    float(
                        atividade.aula_final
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
                fixos[
                    professor
                ].add(
                    self._slot(
                        atividade.dia,
                        aula,
                    )
                )

        # ----------------------------------------------
        # PA / PV
        # ----------------------------------------------

        projetos = defaultdict(
            dict
        )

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

            ano = self._norm_ano(
                partes[1]
            )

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

        slots_por_ano = defaultdict(
            set
        )

        for (
            ano_tipo,
            props,
        ) in projetos.items():

            ano, _tipo = (
                ano_tipo
            )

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
                    self._slot(
                        dia,
                        aula,
                    )
                )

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

                ano = self._norm_ano(
                    ano
                )

                fixos[
                    nome
                ] |= (
                    slots_por_ano.get(
                        ano,
                        set(),
                    )
                )

        return fixos

    # ==================================================
    # INDISPONIBILIDADE
    # ==================================================

    def _indisponibilidade(
        self,
    ):
        """
        Indisponibilidade:

        - bloqueia A DEFINIR;
        - não consome CH.
        """

        bloqueados = defaultdict(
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
                bloqueados[
                    nome
                ].add(
                    self._clean_slot(
                        slot
                    )
                )

        return bloqueados

    # ==================================================
    # PLANEJAMENTO COLETIVO
    # ==================================================

    def _reunioes_por_professor_slot(
        self,
    ):
        """
        Retorna:

        {
            PROF: {
                SLOT: [BoolVars de planejamento coletivo]
            }
        }

        Cada reuniao_var já representa ocupação
        slot a slot.
        """

        resultado = defaultdict(
            lambda: defaultdict(
                list
            )
        )

        if not self.reuniao_vars:
            return resultado

        planos = {
            plan.nome: plan
            for plan
            in getattr(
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
                    professor
                )
                for professor
                in self.matcher.filtrar_professores(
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
                ) in slots_dict.items():

                    resultado[
                        professor
                    ][
                        self._clean_slot(
                            slot_id
                        )
                    ].append(
                        var_reuniao
                    )

        return resultado

    def _carga_reunioes_por_professor(
        self,
    ):
        """
        Quantidade de períodos de planejamento
        coletivo por professor.

        A posição pode variar, mas a duração da
        reunião é conhecida.
        """

        carga = defaultdict(
            int
        )

        if not self.reuniao_vars:
            return carga

        planos = {
            plan.nome: plan
            for plan
            in getattr(
                self.base,
                "planejamentos",
                [],
            )
            or []
        }

        for nome_plan in (
            self.reuniao_vars.keys()
        ):
            plan = planos.get(
                nome_plan
            )

            if not plan:
                continue

            try:
                tamanho = int(
                    float(
                        plan.tamanho
                    )
                )

            except (
                TypeError,
                ValueError,
            ):
                continue

            participantes = {
                self._norm(
                    professor
                )
                for professor
                in self.matcher.filtrar_professores(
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
                carga[
                    professor
                ] += tamanho

        return carga

    # ==================================================
    # BLOQUEIO DOS SLOTS FIXOS
    # ==================================================

    def _bloquear_slots_fixos(
        self,
        nome,
        slots_fixos,
        aulas_por_slot,
        reunioes_por_slot,
    ):
        """
        PA/PV e atividades avulsas são soberanos.

        Para cada slot fixo:

            AULA = 0
            PLAN COLETIVO = 0

        A DEFINIR é bloqueado na própria criação
        das variáveis.
        """

        for slot_fixo in (
            slots_fixos
        ):
            # ------------------------------------------
            # AULAS
            # ------------------------------------------

            for var_aula in (
                aulas_por_slot[
                    nome
                ].get(
                    slot_fixo,
                    [],
                )
            ):
                self.model.Add(
                    var_aula == 0
                )

            # ------------------------------------------
            # PLANEJAMENTO COLETIVO
            # ------------------------------------------

            for var_reuniao in (
                reunioes_por_slot[
                    nome
                ].get(
                    slot_fixo,
                    [],
                )
            ):
                self.model.Add(
                    var_reuniao == 0
                )

    # ==================================================
    # BUILD
    # ==================================================

    def build(
        self,
    ):
        logging.info(
            "🧩 Construindo A DEFINIR flexível "
            "a partir da CH docente..."
        )

        slot_ids = (
            self._slot_ids()
        )

        carga_aulas = (
            self._carga_aulas_por_professor()
        )

        aulas_por_slot = (
            self._aulas_por_professor_slot()
        )

        fixos = (
            self._slots_fixos_por_professor()
        )

        indisponiveis = (
            self._indisponibilidade()
        )

        reunioes_por_slot = (
            self._reunioes_por_professor_slot()
        )

        carga_reunioes = (
            self._carga_reunioes_por_professor()
        )

        professores_aplicados = 0

        total_slots_fixos_bloqueados = 0

        for professor in (
            self.base.professores
        ):
            nome = self._norm(
                professor.nome
            )

            if nome in self.INVALIDOS:
                continue

            try:
                ch_total = int(
                    float(
                        getattr(
                            professor,
                            "carga_horaria",
                            getattr(
                                professor,
                                "ch",
                                0,
                            ),
                        )
                    )
                )

            except (
                TypeError,
                ValueError,
            ):
                continue

            if ch_total <= 0:
                continue

            # ==========================================
            # CARGAS OBRIGATÓRIAS
            # ==========================================

            carga_fixa_aulas = (
                carga_aulas.get(
                    nome,
                    0,
                )
            )

            slots_fixos = (
                fixos.get(
                    nome,
                    set(),
                )
            )

            carga_fixa_extra = len(
                slots_fixos
            )

            carga_coletivos = (
                carga_reunioes.get(
                    nome,
                    0,
                )
            )

            carga_obrigatoria = (
                carga_fixa_aulas
                + carga_fixa_extra
                + carga_coletivos
            )

            # ==========================================
            # A DEFINIR ALVO
            # ==========================================

            adef_alvo = max(
                0,
                ch_total
                - carga_obrigatoria,
            )

            self.a_definir_alvo[
                nome
            ] = adef_alvo

            self.carga_base_por_professor[
                nome
            ] = {
                "ch": ch_total,
                "aulas": carga_fixa_aulas,
                "fixos": carga_fixa_extra,
                "coletivos": carga_coletivos,
                "adef_alvo": adef_alvo,
            }

            slots_indisponiveis = (
                indisponiveis.get(
                    nome,
                    set(),
                )
            )

            # ==========================================
            # BLOQUEIO RÍGIDO DE PA/PV/AVULSAS
            # ==========================================

            self._bloquear_slots_fixos(
                nome=nome,
                slots_fixos=slots_fixos,
                aulas_por_slot=aulas_por_slot,
                reunioes_por_slot=reunioes_por_slot,
            )

            total_slots_fixos_bloqueados += (
                len(
                    slots_fixos
                )
            )

            # ==========================================
            # DIAGNÓSTICO
            # ==========================================

            logging.info(
                f"CH_DIAG {nome}: "
                f"CH={ch_total}, "
                f"Aulas={carga_fixa_aulas}, "
                f"PA/PV+Avulsas={carga_fixa_extra}, "
                f"PlanColetivo={carga_coletivos}, "
                f"ADEF_Alvo={adef_alvo}, "
                f"Indisponiveis="
                f"{len(slots_indisponiveis)}"
            )

            # ==========================================
            # VARIÁVEIS A DEFINIR
            # ==========================================

            self.a_definir_vars[
                nome
            ] = {}

            for slot_id in (
                slot_ids
            ):
                var_adef = (
                    self.model.NewBoolVar(
                        f"adef_"
                        f"{nome}_"
                        f"{slot_id}"
                    )
                )

                self.a_definir_vars[
                    nome
                ][
                    slot_id
                ] = var_adef

                # --------------------------------------
                # BLOQUEIOS FIXOS E INDISPONIBILIDADE
                # --------------------------------------

                if (
                    slot_id
                    in slots_fixos
                    or slot_id
                    in slots_indisponiveis
                ):
                    self.model.Add(
                        var_adef == 0
                    )

                    continue

                # --------------------------------------
                # NÃO SOBREPÕE AULA
                # --------------------------------------

                for var_aula in (
                    aulas_por_slot[
                        nome
                    ].get(
                        slot_id,
                        [],
                    )
                ):
                    self.model.AddBoolOr(
                        [
                            var_adef.Not(),
                            var_aula.Not(),
                        ]
                    )

                # --------------------------------------
                # NÃO SOBREPÕE PLAN COLETIVO
                # --------------------------------------

                for var_reuniao in (
                    reunioes_por_slot[
                        nome
                    ].get(
                        slot_id,
                        [],
                    )
                ):
                    self.model.AddBoolOr(
                        [
                            var_adef.Not(),
                            var_reuniao.Not(),
                        ]
                    )

            # ==========================================
            # TOTAL AGREGADO DE A DEFINIR
            # ==========================================
            #
            # Em vez de colocar 30 BoolVars deste
            # professor separadamente no objetivo,
            # criamos uma única IntVar representando
            # quantos A DEFINIR foram efetivamente
            # alocados.
            #
            # Domínio:
            #
            #     0 .. ADEF_ALVO
            #
            # Equação:
            #
            #     total_adef
            #     =
            #     soma das BoolVars ADEF
            #
            # Como o domínio já termina em adef_alvo,
            # o antigo:
            #
            #     sum(ADEF) <= adef_alvo
            #
            # torna-se desnecessário.
            # ==========================================

            total_adef = (
                self.model.NewIntVar(
                    0,
                    adef_alvo,
                    f"total_adef_{nome}",
                )
            )

            self.model.Add(
                total_adef
                ==
                sum(
                    self.a_definir_vars[
                        nome
                    ].values()
                )
            )

            self.a_definir_total_vars[
                nome
            ] = total_adef

            professores_aplicados += 1

        logging.info(
            f"✅ A DEFINIR flexível aplicado a "
            f"{professores_aplicados} professores."
        )

        logging.info(
            f"🧮 Variáveis agregadas de A DEFINIR: "
            f"{len(self.a_definir_total_vars)}"
        )

        logging.info(
            f"🔒 Slots fixos de PA/PV/avulsas "
            f"bloqueados contra outras atividades: "
            f"{total_slots_fixos_bloqueados}"
        )

        return professores_aplicados