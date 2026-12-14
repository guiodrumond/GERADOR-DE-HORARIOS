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
        - ATIVIDADES AVULSAS FIXAS
        - ATIVIDADES AVULSAS LIVRES
        - ATIVIDADES MAGNÉTICAS
        - PLANEJAMENTO COLETIVO

    A carga horária contratual funciona como TETO.

    ==================================================
    A DEFINIR
    ==================================================

    A DEFINIR representa a parcela restante da CH.

    - ocupa slots reais da grade;
    - não pode ultrapassar A_DEFINIR_ALVO;
    - não precisa ser integralmente alocado se não
      houver espaço disponível no turno;
    - não pode sobrepor:
        aulas,
        PA/PV,
        atividades avulsas fixas,
        atividades avulsas livres,
        atividades magnéticas,
        planejamento coletivo,
        indisponibilidade.

    ==================================================
    PA/PV E ATIVIDADES AVULSAS FIXAS
    ==================================================

    - são ocupações fixas;
    - consomem CH;
    - bloqueiam diretamente os slots.

    ==================================================
    ATIVIDADES AVULSAS LIVRES
    ==================================================

    - possuem duração obrigatória conhecida;
    - portanto consomem CH independentemente do
      horário escolhido;
    - possuem posição escolhida pelo Solver;
    - bloqueiam A DEFINIR condicionalmente nos
      slots efetivamente ocupados.

    ==================================================
    ATIVIDADES MAGNÉTICAS
    ==================================================

    - possuem quantidade semanal obrigatória;
    - portanto consomem CH independentemente da
      posição escolhida;
    - cada período magnético possui posição escolhida
      individualmente pelo Solver;
    - NÃO precisam formar bloco contínuo;
    - bloqueiam A DEFINIR condicionalmente nos
      slots escolhidos;
    - na V1 somente polaridade 1 é considerada.

    Exemplo:

        PROFESSOR
        ARTIC PLAN 2 ANO
        Aulas = 6

    significa que 6 períodos da CH são reservados
    obrigatoriamente para ARTIC PLAN 2 ANO.

    O objetivo magnético decidirá se esses períodos
    conseguem coincidir com os períodos magnéticos
    dos demais professores do mesmo grupo.

    ==================================================
    PLANEJAMENTO COLETIVO
    ==================================================

    - possui duração conhecida;
    - consome CH;
    - possui posição escolhida pelo Solver.

    ==================================================
    INDISPONIBILIDADE
    ==================================================

    - bloqueia o professor;
    - impede A DEFINIR;
    - NÃO consome CH.

    ==================================================
    TOTAL A DEFINIR
    ==================================================

    total_adef_professor
    ==
    sum(a_definir_vars[professor].values())

    ==================================================
    SAÍDAS
    ==================================================

    self.a_definir_vars

    self.a_definir_total_vars

    self.a_definir_alvo

    self.carga_base_por_professor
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
        atividade_vars=None,
        atividade_info=None,
        atividade_ocupacao_vars=None,
        magnetica_ocupacao_vars=None,
    ):
        self.model = model
        self.variables = variables
        self.base = base

        self.reuniao_vars = (
            reuniao_vars
            or {}
        )

        # ==================================================
        # ATIVIDADES AVULSAS
        # ==================================================

        self.atividade_vars = (
            atividade_vars
            or {}
        )

        self.atividade_info = (
            atividade_info
            or {}
        )

        self.atividade_ocupacao_vars = (
            atividade_ocupacao_vars
            or {}
        )

        # ==================================================
        # ATIVIDADES MAGNÉTICAS
        # ==================================================
        #
        # Estrutura esperada:
        #
        # {
        #     PROFESSOR: {
        #         "SEG_1": [BoolVar, ...],
        #         "SEG_2": [BoolVar, ...],
        #         ...
        #     }
        # }
        #
        # Cada BoolVar representa ocupação real
        # daquele slot pela atividade magnética.
        # ==================================================

        self.magnetica_ocupacao_vars = (
            magnetica_ocupacao_vars
            or {}
        )

        # ==================================================
        # SAÍDAS
        # ==================================================

        self.a_definir_vars = {}

        self.a_definir_total_vars = {}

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

        # ----------------------------------------------
        # PROFESSOR DIRETO
        # ----------------------------------------------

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

                try:
                    dia, aula_inicio = (
                        self._clean_slot(
                            slot_inicio
                        )
                        .split("_")
                    )

                    aula_inicio = int(
                        aula_inicio
                    )

                except (
                    TypeError,
                    ValueError,
                ):
                    continue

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
    # PA / PV E ATIVIDADES AVULSAS FIXAS
    # ==================================================

    def _slots_fixos_por_professor(
        self,
    ):
        """
        Retorna slots que:

        - são obrigatórios;
        - consomem CH;
        - possuem posição fixa;
        - bloqueiam o professor.

        Inclui:

        PA
        PV
        atividades avulsas FIXAS

        Não inclui:

        atividades avulsas LIVRES
        atividades MAGNÉTICAS

        Essas possuem posição decidida pelo Solver.

        Usa set() para evitar dupla contagem de slots.
        """

        fixos = defaultdict(
            set
        )

        # ==================================================
        # ATIVIDADES AVULSAS FIXAS
        # ==================================================

        for atividade in (
            getattr(
                self.base,
                "atividades_avulsas",
                [],
            )
            or []
        ):
            professor = self._norm(
                atividade.professor
            )

            if professor in self.INVALIDOS:
                continue

            if not getattr(
                atividade,
                "fixa",
                False,
            ):
                continue

            try:
                aula_inicial = int(
                    float(
                        atividade.aula_inicial
                    )
                )

                tamanho = int(
                    float(
                        atividade.aulas
                    )
                )

            except (
                TypeError,
                ValueError,
            ):
                continue

            aula_final = (
                aula_inicial
                + tamanho
                - 1
            )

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

        # ==================================================
        # PA / PV
        # ==================================================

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
    # CARGA DAS ATIVIDADES AVULSAS
    # ==================================================

    def _carga_avulsas_por_professor(
        self,
    ):
        """
        Retorna a duração TOTAL das atividades
        avulsas de cada professor.

        Inclui:

        - atividades fixas;
        - atividades livres.

        A atividade livre também consome CH porque
        sua duração é obrigatória, mesmo que sua
        posição ainda seja decisão do Solver.
        """

        carga = defaultdict(
            int
        )

        for atividade in (
            getattr(
                self.base,
                "atividades_avulsas",
                [],
            )
            or []
        ):
            professor = self._norm(
                getattr(
                    atividade,
                    "professor",
                    None,
                )
            )

            if professor in self.INVALIDOS:
                continue

            try:
                tamanho = int(
                    float(
                        atividade.aulas
                    )
                )

            except (
                TypeError,
                ValueError,
            ):
                continue

            if tamanho <= 0:
                continue

            carga[
                professor
            ] += tamanho

        return carga

    # ==================================================
    # CARGA DAS ATIVIDADES MAGNÉTICAS
    # ==================================================

    def _carga_magneticas_por_professor(
        self,
    ):
        """
        Retorna a quantidade TOTAL de períodos
        magnéticos obrigatórios por professor.

        Na V1 somente atividades com polaridade 1
        participam da carga magnética.

        A posição é variável, mas a quantidade
        semanal é obrigatória.

        Portanto:

        ARTIC PLAN 2 ANO
        Aulas = 6

        consome 6 períodos da CH do professor.
        """

        carga = defaultdict(
            int
        )

        for atividade in (
            getattr(
                self.base,
                "atividades_magneticas",
                [],
            )
            or []
        ):
            if not getattr(
                atividade,
                "atrativa",
                False,
            ):
                continue

            professor = self._norm(
                getattr(
                    atividade,
                    "professor",
                    None,
                )
            )

            if professor in self.INVALIDOS:
                continue

            try:
                tamanho = int(
                    float(
                        atividade.aulas
                    )
                )

            except (
                TypeError,
                ValueError,
            ):
                continue

            if tamanho <= 0:
                continue

            carga[
                professor
            ] += tamanho

        return carga

    # ==================================================
    # CARGA PA/PV
    # ==================================================

    def _carga_pa_pv_por_professor(
        self,
    ):
        """
        Retorna apenas a carga de PA/PV.

        A contagem é feita por slots fixos de PA/PV,
        separadamente das atividades avulsas.

        Isso evita usar o conjunto combinado
        PA/PV + avulsas para calcular a CH obrigatória.
        """

        carga = defaultdict(
            int
        )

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

            slots_professor = set()

            for ano in str(
                anos_atuacao
            ).split(","):

                ano = self._norm_ano(
                    ano
                )

                slots_professor |= (
                    slots_por_ano.get(
                        ano,
                        set(),
                    )
                )

            carga[
                nome
            ] = len(
                slots_professor
            )

        return carga

    # ==================================================
    # ATIVIDADES AVULSAS LIVRES POR SLOT
    # ==================================================

    def _avulsas_livres_por_professor_slot(
        self,
    ):
        """
        Normaliza o mapa produzido pela
        AtividadesAvulsasConstraint:

        {
            PROF: {
                SLOT: [BoolVars]
            }
        }

        Cada BoolVar indica que uma atividade livre
        ocupará o slot caso determinada janela seja
        escolhida.
        """

        resultado = defaultdict(
            lambda: defaultdict(
                list
            )
        )

        for (
            professor,
            slots_dict,
        ) in (
            self.atividade_ocupacao_vars.items()
        ):
            nome = self._norm(
                professor
            )

            if nome in self.INVALIDOS:
                continue

            for (
                slot_id,
                vars_ocupacao,
            ) in slots_dict.items():

                slot_limpo = (
                    self._clean_slot(
                        slot_id
                    )
                )

                for var in (
                    vars_ocupacao
                    or []
                ):
                    resultado[
                        nome
                    ][
                        slot_limpo
                    ].append(
                        var
                    )

        return resultado

    # ==================================================
    # ATIVIDADES MAGNÉTICAS POR SLOT
    # ==================================================

    def _magneticas_por_professor_slot(
        self,
    ):
        """
        Normaliza o mapa produzido pela
        AtividadesMagneticasConstraint:

        {
            PROF: {
                SLOT: [BoolVars]
            }
        }

        Diferentemente da atividade avulsa livre,
        a BoolVar magnética já representa diretamente
        a ocupação daquele slot.
        """

        resultado = defaultdict(
            lambda: defaultdict(
                list
            )
        )

        for (
            professor,
            slots_dict,
        ) in (
            self.magnetica_ocupacao_vars.items()
        ):
            nome = self._norm(
                professor
            )

            if nome in self.INVALIDOS:
                continue

            for (
                slot_id,
                vars_ocupacao,
            ) in slots_dict.items():

                slot_limpo = (
                    self._clean_slot(
                        slot_id
                    )
                )

                for var in (
                    vars_ocupacao
                    or []
                ):
                    resultado[
                        nome
                    ][
                        slot_limpo
                    ].append(
                        var
                    )

        return resultado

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
                slots
                or []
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
                SLOT: [
                    BoolVars de planejamento coletivo
                ]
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
            in (
                getattr(
                    self.base,
                    "planejamentos",
                    [],
                )
                or []
            )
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
        PA/PV e atividades avulsas FIXAS
        são soberanos.

        Para cada slot fixo:

        AULA = 0
        PLAN COLETIVO = 0

        A DEFINIR é bloqueado na própria criação
        das variáveis.

        Atividades avulsas LIVRES e atividades
        MAGNÉTICAS não entram aqui.

        A posição delas é variável e o conflito
        é modelado posteriormente com BoolOr.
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

        # PA/PV + avulsas FIXAS por posição.
        slots_fixos = (
            self._slots_fixos_por_professor()
        )

        # ==================================================
        # CARGAS OBRIGATÓRIAS
        # ==================================================

        carga_pa_pv = (
            self._carga_pa_pv_por_professor()
        )

        carga_avulsas = (
            self._carga_avulsas_por_professor()
        )

        carga_magneticas = (
            self._carga_magneticas_por_professor()
        )

        carga_reunioes = (
            self._carga_reunioes_por_professor()
        )

        # ==================================================
        # OCUPAÇÕES VARIÁVEIS
        # ==================================================

        indisponiveis = (
            self._indisponibilidade()
        )

        reunioes_por_slot = (
            self._reunioes_por_professor_slot()
        )

        avulsas_livres_por_slot = (
            self._avulsas_livres_por_professor_slot()
        )

        magneticas_por_slot = (
            self._magneticas_por_professor_slot()
        )

        professores_aplicados = 0

        total_slots_fixos_bloqueados = 0

        total_conflitos_adef_avulsa = 0

        total_conflitos_adef_magnetica = 0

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
            # CARGAS OBRIGATÓRIAS DO PROFESSOR
            # ==========================================

            carga_fixa_aulas = (
                carga_aulas.get(
                    nome,
                    0,
                )
            )

            carga_fixa_pa_pv = (
                carga_pa_pv.get(
                    nome,
                    0,
                )
            )

            carga_atividades = (
                carga_avulsas.get(
                    nome,
                    0,
                )
            )

            carga_magnetica = (
                carga_magneticas.get(
                    nome,
                    0,
                )
            )

            carga_coletivos = (
                carga_reunioes.get(
                    nome,
                    0,
                )
            )

            carga_obrigatoria = (
                carga_fixa_aulas
                + carga_fixa_pa_pv
                + carga_atividades
                + carga_magnetica
                + carga_coletivos
            )

            # ==========================================
            # DIAGNÓSTICO DE SOBRECARGA
            # ==========================================
            #
            # Não transformamos isso automaticamente
            # em erro aqui porque a validação estrutural
            # pertence ao fluxo de validação/preflight.
            #
            # Mas registramos explicitamente caso a
            # composição conhecida ultrapasse a CH.
            # ==========================================

            if (
                carga_obrigatoria
                > ch_total
            ):
                logging.warning(
                    f"⚠️ CH excedida para {nome}: "
                    f"CH={ch_total}, "
                    f"Carga obrigatória="
                    f"{carga_obrigatoria}."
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
                "pa_pv": carga_fixa_pa_pv,
                "avulsas": carga_atividades,
                "magneticas": carga_magnetica,
                "coletivos": carga_coletivos,
                "adef_alvo": adef_alvo,
            }

            fixos_professor = (
                slots_fixos.get(
                    nome,
                    set(),
                )
            )

            slots_indisponiveis = (
                indisponiveis.get(
                    nome,
                    set(),
                )
            )

            # ==========================================
            # BLOQUEIO RÍGIDO
            # PA/PV E AVULSAS FIXAS
            # ==========================================

            self._bloquear_slots_fixos(
                nome=nome,
                slots_fixos=fixos_professor,
                aulas_por_slot=aulas_por_slot,
                reunioes_por_slot=reunioes_por_slot,
            )

            total_slots_fixos_bloqueados += (
                len(
                    fixos_professor
                )
            )

            # ==========================================
            # DIAGNÓSTICO
            # ==========================================

            logging.info(
                f"CH_DIAG {nome}: "
                f"CH={ch_total}, "
                f"Aulas={carga_fixa_aulas}, "
                f"PA/PV={carga_fixa_pa_pv}, "
                f"Avulsas={carga_atividades}, "
                f"Magneticas={carga_magnetica}, "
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

                # ======================================
                # FIXOS E INDISPONIBILIDADE
                # ======================================

                if (
                    slot_id
                    in fixos_professor
                    or slot_id
                    in slots_indisponiveis
                ):
                    self.model.Add(
                        var_adef == 0
                    )

                    continue

                # ======================================
                # NÃO SOBREPÕE AULA
                # ======================================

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

                # ======================================
                # NÃO SOBREPÕE PLAN COLETIVO
                # ======================================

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

                # ======================================
                # NÃO SOBREPÕE ATIVIDADE AVULSA LIVRE
                # ======================================
                #
                # atividade_ocupacao_vars já projeta
                # cada janela para todos os slots
                # efetivamente ocupados por ela.
                #
                # Portanto:
                #
                # ADEF(slot) = 1
                # AVULSA(slot) = 1
                #
                # são incompatíveis.
                # ======================================

                vars_avulsa = list(
                    dict.fromkeys(
                        avulsas_livres_por_slot[
                            nome
                        ].get(
                            slot_id,
                            [],
                        )
                    )
                )

                for var_avulsa in (
                    vars_avulsa
                ):
                    self.model.AddBoolOr(
                        [
                            var_adef.Not(),
                            var_avulsa.Not(),
                        ]
                    )

                    total_conflitos_adef_avulsa += 1

                # ======================================
                # NÃO SOBREPÕE ATIVIDADE MAGNÉTICA
                # ======================================
                #
                # A BoolVar magnética representa
                # diretamente a ocupação daquele slot.
                #
                # Portanto:
                #
                # ADEF(slot) = 1
                # MAGNETICA(slot) = 1
                #
                # são incompatíveis.
                # ======================================

                vars_magnetica = list(
                    dict.fromkeys(
                        magneticas_por_slot[
                            nome
                        ].get(
                            slot_id,
                            [],
                        )
                    )
                )

                for var_magnetica in (
                    vars_magnetica
                ):
                    self.model.AddBoolOr(
                        [
                            var_adef.Not(),
                            var_magnetica.Not(),
                        ]
                    )

                    total_conflitos_adef_magnetica += 1

            # ==========================================
            # TOTAL AGREGADO DE A DEFINIR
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

        # ==================================================
        # RESUMO
        # ==================================================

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

        logging.info(
            f"🧩 Conflitos A DEFINIR x "
            f"atividade avulsa livre: "
            f"{total_conflitos_adef_avulsa}"
        )

        logging.info(
            f"🧲 Conflitos A DEFINIR x "
            f"atividade magnética: "
            f"{total_conflitos_adef_magnetica}"
        )

        return professores_aplicados