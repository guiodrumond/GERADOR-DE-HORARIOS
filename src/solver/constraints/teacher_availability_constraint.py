import logging


class TeacherAvailabilityConstraint:
    """
    RESTRIÇÃO DE DISPONIBILIDADE DOCENTE

    Impede que qualquer bloco de aulas ocupe um slot
    marcado como indisponível para o professor.

    IMPORTANTE:

    As variáveis de decisão dos blocos representam
    o INÍCIO do bloco.

    Portanto, para um bloco de tamanho 2 iniciado em TER_5,
    é necessário verificar:

        TER_5
        TER_6

    Se QUALQUER slot ocupado pelo bloco estiver marcado
    como indisponível para o professor, a variável
    correspondente ao início do bloco é fixada em 0.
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
    ):
        self.model = model
        self.variables = variables
        self.base = base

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

    def _slot(
        self,
        dia,
        aula,
    ):
        return (
            f"{self._norm(dia)}_"
            f"{int(float(aula))}"
        )

    def _extrair_slot(
        self,
        slot_key,
    ):
        """
        Normaliza os diferentes formatos possíveis
        de chave utilizados em variables:

            Objeto Slot
            ("SEG", 1)
            "SEG_1"

        Retorna:

            ("SEG", 1)

        ou:

            (None, None)
        """

        dia = None
        aula = None

        # ----------------------------------------------
        # OBJETO SLOT
        # ----------------------------------------------

        if (
            hasattr(
                slot_key,
                "dia",
            )
            and hasattr(
                slot_key,
                "aula",
            )
        ):
            dia = self._norm(
                slot_key.dia
            )

            try:
                aula = int(
                    float(
                        slot_key.aula
                    )
                )

            except (
                TypeError,
                ValueError,
            ):
                return (
                    None,
                    None,
                )

        # ----------------------------------------------
        # TUPLA
        # ----------------------------------------------

        elif (
            isinstance(
                slot_key,
                tuple,
            )
            and len(
                slot_key
            ) == 2
        ):
            dia = self._norm(
                slot_key[0]
            )

            try:
                aula = int(
                    float(
                        slot_key[1]
                    )
                )

            except (
                TypeError,
                ValueError,
            ):
                return (
                    None,
                    None,
                )

        # ----------------------------------------------
        # STRING
        # ----------------------------------------------

        elif isinstance(
            slot_key,
            str,
        ):
            texto = (
                slot_key
                .strip()
                .replace(
                    " ",
                    "_",
                )
            )

            partes = texto.split(
                "_"
            )

            if len(
                partes
            ) != 2:
                return (
                    None,
                    None,
                )

            dia = self._norm(
                partes[0]
            )

            try:
                aula = int(
                    float(
                        partes[1]
                    )
                )

            except (
                TypeError,
                ValueError,
            ):
                return (
                    None,
                    None,
                )

        if (
            not dia
            or aula is None
        ):
            return (
                None,
                None,
            )

        return (
            dia,
            aula,
        )

    # ==================================================
    # MAPA DE ATRIBUIÇÕES
    # ==================================================

    def _mapa_atribuicoes(
        self,
    ):
        """
        Retorna:

        {
            (TURMA, COMPONENTE): {
                PROFESSOR,
                ...
            }
        }

        Usa set() para suportar corretamente
        eventuais blocos compartilhados.
        """

        mapa = {}

        for atrib in (
            self.base.atribuicoes
        ):
            professor = self._norm(
                atrib.professor
            )

            if professor in self.INVALIDOS:
                continue

            chave = (
                self._norm(
                    atrib.turma
                ),
                self._norm(
                    atrib.especialidade
                ),
            )

            if chave not in mapa:
                mapa[
                    chave
                ] = set()

            mapa[
                chave
            ].add(
                professor
            )

        return mapa

    # ==================================================
    # PROFESSORES DO BLOCO
    # ==================================================

    def _profs_do_bloco(
        self,
        bloco,
        mapa_atribuicoes,
    ):
        """
        Descobre todos os professores envolvidos
        no bloco.

        Considera:

        1. professor diretamente informado no bloco;
        2. atribuições por turma + componente;
        3. blocos com várias turmas;
        4. blocos com vários componentes.
        """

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

        turma_bloco = getattr(
            bloco,
            "turma",
            "",
        )

        turmas = str(
            turma_bloco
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
                    mapa_atribuicoes.get(
                        chave,
                        set(),
                    )
                )

        return professores

    # ==================================================
    # DISPONIBILIDADE NORMALIZADA
    # ==================================================

    def _disponibilidade_normalizada(
        self,
    ):
        """
        Retorna:

        {
            PROFESSOR: {
                "SEG_1",
                "SEG_2",
                ...
            }
        }
        """

        resultado = {}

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

            if (
                not nome
                or nome
                in self.INVALIDOS
            ):
                continue

            resultado[
                nome
            ] = set()

            for slot_key in (
                slots or []
            ):
                dia, aula = (
                    self._extrair_slot(
                        slot_key
                    )
                )

                if (
                    dia is None
                    or aula is None
                ):
                    logging.warning(
                        f"⚠️ Slot de indisponibilidade "
                        f"não reconhecido para "
                        f"{nome}: {slot_key}"
                    )

                    continue

                resultado[
                    nome
                ].add(
                    self._slot(
                        dia,
                        aula,
                    )
                )

        return resultado

    # ==================================================
    # BUILD
    # ==================================================

    def build(
        self,
    ):
        disponibilidade = (
            self._disponibilidade_normalizada()
        )

        if not disponibilidade:
            return

        logging.info(
            "Aplicando restrições de disponibilidade "
            "docente com projeção do tamanho completo "
            "dos blocos..."
        )

        mapa_atribuicoes = (
            self._mapa_atribuicoes()
        )

        bloqueios_realizados = 0

        blocos_analisados = 0

        posicoes_analisadas = 0

        # Guarda BoolVars já bloqueadas para evitar
        # adicionar cp_var == 0 repetidamente caso
        # mais de um professor envolvido no bloco
        # tenha indisponibilidade na mesma posição.
        vars_bloqueadas = set()

        # ==================================================
        # PERCORRE OS BLOCOS REAIS
        # ==================================================

        for bloco in (
            self.base.blocos
        ):
            if (
                bloco.id
                not in self.variables
            ):
                continue

            professores = (
                self._profs_do_bloco(
                    bloco,
                    mapa_atribuicoes,
                )
            )

            if not professores:
                continue

            # Só precisamos analisar professores
            # que efetivamente possuem algum bloqueio.
            professores_com_bloqueio = {
                professor
                for professor
                in professores
                if professor
                in disponibilidade
            }

            if not (
                professores_com_bloqueio
            ):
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
                logging.warning(
                    f"⚠️ Tamanho inválido no bloco "
                    f"{bloco.id}: "
                    f"{getattr(bloco, 'tamanho', None)}"
                )

                continue

            if tamanho <= 0:
                continue

            blocos_analisados += 1

            # ==================================================
            # CADA VARIÁVEL É UMA POSSÍVEL POSIÇÃO DE INÍCIO
            # ==================================================

            for (
                slot_inicio,
                cp_var,
            ) in self.variables[
                bloco.id
            ].items():

                posicoes_analisadas += 1

                dia, aula_inicio = (
                    self._extrair_slot(
                        slot_inicio
                    )
                )

                if (
                    dia is None
                    or aula_inicio is None
                ):
                    logging.warning(
                        f"⚠️ Não foi possível interpretar "
                        f"o slot inicial "
                        f"{slot_inicio} "
                        f"do bloco {bloco.id}."
                    )

                    continue

                # ==================================================
                # PROJETA TODO O BLOCO
                # ==================================================
                #
                # Exemplo:
                #
                # início = SEX_5
                # tamanho = 2
                #
                # ocupa:
                #
                # SEX_5
                # SEX_6
                #
                # Basta UM desses slots estar indisponível
                # para tornar este início impossível.
                # ==================================================

                slots_ocupados = {
                    self._slot(
                        dia,
                        aula_inicio
                        + offset,
                    )
                    for offset
                    in range(
                        tamanho
                    )
                }

                bloquear = False

                detalhes_conflito = []

                for professor in (
                    professores_com_bloqueio
                ):
                    bloqueados_prof = (
                        disponibilidade.get(
                            professor,
                            set(),
                        )
                    )

                    conflitos = (
                        slots_ocupados
                        & bloqueados_prof
                    )

                    if conflitos:
                        bloquear = True

                        detalhes_conflito.append(
                            (
                                professor,
                                sorted(
                                    conflitos
                                ),
                            )
                        )

                if not bloquear:
                    continue

                # Evita constraint duplicada.
                id_var = id(
                    cp_var
                )

                if id_var not in (
                    vars_bloqueadas
                ):
                    self.model.Add(
                        cp_var == 0
                    )

                    vars_bloqueadas.add(
                        id_var
                    )

                    bloqueios_realizados += 1

                logging.debug(
                    f"INDISPONIBILIDADE: "
                    f"bloco={bloco.id}, "
                    f"inicio={dia}_{aula_inicio}, "
                    f"tamanho={tamanho}, "
                    f"conflitos="
                    f"{detalhes_conflito}"
                )

        logging.info(
            f"✅ FINALIZADO: "
            f"{bloqueios_realizados} posições de "
            f"blocos foram proibidas por "
            f"indisponibilidade docente."
        )

        logging.info(
            f"📊 Disponibilidade: "
            f"{blocos_analisados} blocos e "
            f"{posicoes_analisadas} posições "
            f"de início analisadas."
        )

        return bloqueios_realizados