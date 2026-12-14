import logging
from collections import defaultdict


class AtividadesMagneticasConstraint:
    """
    RESTRIÇÕES RÍGIDAS DAS ATIVIDADES MAGNÉTICAS

    V1:
    - somente polaridade 1 é processada;
    - cada registro cria uma BoolVar por slot semanal;
    - exatamente "aulas" slots devem ser escolhidos;
    - os períodos NÃO precisam ser consecutivos;
    - a atração entre professores não é tratada aqui;
    - a atração será responsabilidade do objetivo magnético.

    Exemplo:

        NATHALIA LUIZA
        ARTIC PLAN 1 ANO
        Aulas = 6
        Polaridade = 1

    gera variáveis:

        mag_0_SEG_1
        mag_0_SEG_2
        ...
        mag_0_SEX_6

    com:

        sum(vars) == 6

    Cada slot magnético é uma ocupação real do professor.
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
        atividade_ocupacao_vars=None,
    ):
        self.model = model
        self.variables = variables
        self.base = base

        self.reuniao_vars = (
            reuniao_vars
            or {}
        )

        # ==================================================
        # ATIVIDADES AVULSAS LIVRES
        # ==================================================
        #
        # Estrutura vinda de AtividadesAvulsasConstraint:
        #
        # {
        #     PROFESSOR: {
        #         SLOT: [BoolVar, ...]
        #     }
        # }
        #
        # Precisamos conhecê-las para impedir:
        #
        # magnética x avulsa livre
        # ==================================================

        self.atividade_ocupacao_vars = (
            atividade_ocupacao_vars
            or {}
        )

        # ==================================================
        # MAPA DE PROFESSORES DAS AULAS
        # ==================================================

        self.mapa_professores = (
            self._criar_mapa_professores()
        )

        # ==================================================
        # SAÍDAS
        # ==================================================
        #
        # magnetica_vars:
        #
        # {
        #     indice: {
        #         "SEG_1": BoolVar,
        #         "SEG_2": BoolVar,
        #         ...
        #     }
        # }
        #
        # Diferentemente da avulsa livre, cada BoolVar
        # representa a ocupação REAL daquele slot.
        # ==================================================

        self.magnetica_vars = {}

        # ==================================================
        # INFORMAÇÕES DAS ATIVIDADES
        # ==================================================
        #
        # {
        #     indice: {
        #         "professor": "...",
        #         "atividade": "...",
        #         "aulas": 6,
        #         "polaridade": 1,
        #     }
        # }
        # ==================================================

        self.magnetica_info = {}

        # ==================================================
        # OCUPAÇÃO POR PROFESSOR E SLOT
        # ==================================================
        #
        # {
        #     PROFESSOR: {
        #         "SEG_1": [BoolVar, ...]
        #     }
        # }
        #
        # Usaremos depois em:
        #
        # - CargaHorariaConstraint
        # - MaxDiasConstraint
        # - GridBuilder
        # ==================================================

        self.magnetica_ocupacao_vars = (
            defaultdict(
                lambda: defaultdict(list)
            )
        )

        # ==================================================
        # GRUPOS MAGNÉTICOS
        # ==================================================
        #
        # {
        #     "ARTIC PLAN 1 ANO": [0, 1, 2, ...]
        # }
        #
        # Guarda os índices das atividades atrativas
        # pertencentes ao mesmo campo magnético.
        #
        # Será especialmente útil para o objetivo.
        # ==================================================

        self.grupos_magneticos = (
            defaultdict(list)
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

    def _slot(
        self,
        dia,
        aula,
    ):
        return (
            f"{self._norm(dia)}_"
            f"{int(float(aula))}"
        )

    def _parse_slot(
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
            self._slot(
                slot.dia,
                slot.aula,
            )
            for slot
            in self.base.slots
        ]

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
    # AULAS POR PROFESSOR E SLOT
    # ==================================================

    def _bloco_ocupa_slot(
        self,
        bloco,
        slot_inicio_id,
        dia_alvo,
        aula_alvo,
    ):
        dia_inicio, aula_inicio = (
            self._parse_slot(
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

        return list(
            dict.fromkeys(
                resultado
            )
        )

    # ==================================================
    # INDISPONIBILIDADE
    # ==================================================

    def _mapear_indisponibilidades(
        self,
    ):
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
                slots
                or []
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
                            self._slot(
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
                            self._slot(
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
                            self._slot(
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
        resultado = defaultdict(set)

        projetos = defaultdict(dict)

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
    # ATIVIDADES AVULSAS FIXAS
    # ==================================================

    def _mapear_avulsas_fixas(
        self,
    ):
        """
        Retorna:

        {
            PROFESSOR: {
                "SEG_1",
                "QUA_3",
                ...
            }
        }

        Somente atividades avulsas FIXAS entram aqui.

        As avulsas livres são tratadas pelas
        BoolVars recebidas em atividade_ocupacao_vars.
        """

        resultado = defaultdict(set)

        for atividade in (
            getattr(
                self.base,
                "atividades_avulsas",
                [],
            )
            or []
        ):

            if not getattr(
                atividade,
                "fixa",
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
                inicio = int(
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

            dia = self._norm(
                atividade.dia
            )

            for aula in range(
                inicio,
                inicio + tamanho,
            ):

                resultado[
                    professor
                ].add(
                    self._slot(
                        dia,
                        aula,
                    )
                )

        return resultado

    # ==================================================
    # ATIVIDADES AVULSAS LIVRES
    # ==================================================

    def _avulsas_livres_por_professor_slot(
        self,
    ):
        resultado = defaultdict(
            lambda: defaultdict(list)
        )

        for (
            professor,
            slots_dict,
        ) in (
            self.atividade_ocupacao_vars
            .items()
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

                for var in (
                    vars_ocupacao
                    or []
                ):

                    resultado[
                        nome
                    ][
                        slot_id
                    ].append(
                        var
                    )

        return resultado

    # ==================================================
    # PLANEJAMENTO COLETIVO
    # ==================================================

    def _reunioes_por_professor_slot(
        self,
    ):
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
            ) in (
                self.reuniao_vars.items()
            ):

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
                f"atividades magnéticas: {e}"
            )

        return resultado

    # ==================================================
    # CONFLITOS ENTRE MAGNÉTICAS DO MESMO PROFESSOR
    # ==================================================

    def _bloquear_conflitos_entre_magneticas(
        self,
    ):
        """
        Se um professor possuir duas atividades
        magnéticas diferentes:

            MARIA
            ARTIC PLAN 2 ANO

            MARIA
            OUTRA

        elas não podem ocupar o mesmo slot.

        Portanto:

            sum(vars magnéticas do professor no slot)
            <= 1
        """

        total = 0

        for (
            professor,
            slots_dict,
        ) in (
            self.magnetica_ocupacao_vars
            .items()
        ):

            for (
                slot_id,
                vars_slot,
            ) in slots_dict.items():

                vars_unicas = list(
                    dict.fromkeys(
                        vars_slot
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

                total += 1

        if total:

            logging.info(
                f"🔒 Conflitos entre "
                f"atividades magnéticas do "
                f"mesmo professor: "
                f"{total} restrições."
            )

        return total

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
            "🧲 ATIVIDADES MAGNÉTICAS"
        )

        logging.info(
            "=" * 60
        )

        atividades = (
            getattr(
                self.base,
                "atividades_magneticas",
                None,
            )
            or []
        )

        # ==================================================
        # SOMENTE POLARIDADE 1 NA V1
        # ==================================================

        atividades = [
            atividade
            for atividade
            in atividades
            if getattr(
                atividade,
                "atrativa",
                False,
            )
        ]

        if not atividades:

            logging.warning(
                "⚠️ Nenhuma atividade "
                "magnética atrativa foi "
                "carregada."
            )

            logging.info(
                "=" * 60
                + "\n"
            )

            return 0

        slot_ids = (
            self._slot_ids()
        )

        slots_validos = set(
            slot_ids
        )

        indisponibilidades = (
            self._mapear_indisponibilidades()
        )

        pa_pv = (
            self._mapear_slots_pa_pv()
        )

        avulsas_fixas = (
            self._mapear_avulsas_fixas()
        )

        avulsas_livres = (
            self._avulsas_livres_por_professor_slot()
        )

        reunioes = (
            self._reunioes_por_professor_slot()
        )

        construidas = 0
        invalidas = 0

        total_vars = 0
        total_bloqueadas_indisp = 0
        total_bloqueadas_pa_pv = 0
        total_bloqueadas_avulsa_fixa = 0
        total_conflitos_aula = 0
        total_conflitos_reuniao = 0
        total_conflitos_avulsa_livre = 0

        # ==================================================
        # ATIVIDADES
        # ==================================================

        for (
            indice,
            atividade_magnetica,
        ) in enumerate(
            atividades
        ):

            professor = self._norm(
                getattr(
                    atividade_magnetica,
                    "professor",
                    None,
                )
            )

            atividade = str(
                getattr(
                    atividade_magnetica,
                    "atividade",
                    "",
                )
                or ""
            ).strip()

            try:
                aulas = int(
                    float(
                        atividade_magnetica.aulas
                    )
                )

            except (
                TypeError,
                ValueError,
            ):

                invalidas += 1

                logging.error(
                    f"❌ Aulas inválidas para "
                    f"atividade magnética "
                    f"'{atividade}' de "
                    f"{professor}."
                )

                continue

            polaridade = int(
                getattr(
                    atividade_magnetica,
                    "polaridade",
                    0,
                )
            )

            # ------------------------------------------
            # VALIDAÇÕES DEFENSIVAS
            # ------------------------------------------

            if (
                professor
                in self.INVALIDOS
            ):

                invalidas += 1

                logging.error(
                    f"❌ Professor inválido em "
                    f"atividade magnética "
                    f"'{atividade}'."
                )

                continue

            if not atividade:

                invalidas += 1

                logging.error(
                    f"❌ Atividade magnética sem "
                    f"nome para {professor}."
                )

                continue

            if aulas <= 0:

                invalidas += 1

                logging.error(
                    f"❌ Atividade magnética "
                    f"'{atividade}' de "
                    f"{professor}: "
                    f"Aulas={aulas}."
                )

                continue

            if aulas > len(
                slots_validos
            ):

                invalidas += 1

                logging.error(
                    f"❌ Atividade magnética "
                    f"'{atividade}' de "
                    f"{professor} solicita "
                    f"{aulas} períodos, mas "
                    f"existem somente "
                    f"{len(slots_validos)} "
                    f"slots semanais."
                )

                continue

            # ==================================================
            # INFORMAÇÕES
            # ==================================================

            self.magnetica_info[
                indice
            ] = {
                "professor": professor,
                "atividade": atividade,
                "aulas": aulas,
                "polaridade": polaridade,
            }

            self.grupos_magneticos[
                self._norm(
                    atividade
                )
            ].append(
                indice
            )

            # ==================================================
            # VARIÁVEIS
            # ==================================================

            vars_atividade = {}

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

            avulsas_fixas_prof = (
                avulsas_fixas.get(
                    professor,
                    set(),
                )
            )

            for slot_id in (
                slot_ids
            ):

                dia, aula = (
                    self._parse_slot(
                        slot_id
                    )
                )

                var = (
                    self.model.NewBoolVar(
                        f"mag_"
                        f"{indice}_"
                        f"{professor}_"
                        f"{slot_id}"
                    )
                )

                vars_atividade[
                    slot_id
                ] = var

                self.magnetica_ocupacao_vars[
                    professor
                ][
                    slot_id
                ].append(
                    var
                )

                total_vars += 1

                # ======================================
                # 1. INDISPONIBILIDADE
                # ======================================

                if (
                    slot_id
                    in indisponiveis_prof
                ):

                    self.model.Add(
                        var == 0
                    )

                    total_bloqueadas_indisp += 1

                # ======================================
                # 2. PA/PV
                # ======================================

                if (
                    slot_id
                    in pa_pv_prof
                ):

                    self.model.Add(
                        var == 0
                    )

                    total_bloqueadas_pa_pv += 1

                # ======================================
                # 3. ATIVIDADE AVULSA FIXA
                # ======================================

                if (
                    slot_id
                    in avulsas_fixas_prof
                ):

                    self.model.Add(
                        var == 0
                    )

                    total_bloqueadas_avulsa_fixa += 1

                # ======================================
                # 4. AULAS
                # ======================================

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

                    self.model.AddBoolOr(
                        [
                            var.Not(),
                            var_aula.Not(),
                        ]
                    )

                    total_conflitos_aula += 1

                # ======================================
                # 5. PLANEJAMENTO COLETIVO
                # ======================================

                for var_reuniao in (
                    reunioes[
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

                    total_conflitos_reuniao += 1

                # ======================================
                # 6. ATIVIDADE AVULSA LIVRE
                # ======================================

                for var_avulsa in (
                    avulsas_livres[
                        professor
                    ].get(
                        slot_id,
                        [],
                    )
                ):

                    self.model.AddBoolOr(
                        [
                            var.Not(),
                            var_avulsa.Not(),
                        ]
                    )

                    total_conflitos_avulsa_livre += 1

            # ==================================================
            # QUANTIDADE OBRIGATÓRIA DE PERÍODOS
            # ==================================================
            #
            # Exemplo:
            #
            # Aulas = 6
            #
            # exatamente seis das 30 BoolVars
            # deverão assumir valor 1.
            # ==================================================

            self.model.Add(
                sum(
                    vars_atividade.values()
                )
                == aulas
            )

            self.magnetica_vars[
                indice
            ] = vars_atividade

            construidas += 1

            logging.info(
                f"🧲 {professor}, "
                f"'{atividade}', "
                f"{aulas} período(s), "
                f"{len(vars_atividade)} "
                f"slots candidatos."
            )

        # ==================================================
        # MAGNÉTICA X MAGNÉTICA DO MESMO PROFESSOR
        # ==================================================

        conflitos_entre_magneticas = (
            self._bloquear_conflitos_entre_magneticas()
        )

        # ==================================================
        # RESUMO DOS GRUPOS
        # ==================================================

        logging.info(
            "-" * 60
        )

        logging.info(
            "🧲 CAMPOS MAGNÉTICOS"
        )

        for (
            nome_grupo,
            indices,
        ) in sorted(
            self.grupos_magneticos.items()
        ):

            professores = {
                self.magnetica_info[
                    indice
                ][
                    "professor"
                ]
                for indice
                in indices
                if indice
                in self.magnetica_info
            }

            quantidade = len(
                professores
            )

            pares = (
                quantidade
                * (
                    quantidade
                    - 1
                )
                // 2
            )

            logging.info(
                f"🧲 {nome_grupo}: "
                f"{quantidade} professor(es), "
                f"{pares} par(es) magnético(s)."
            )

        # ==================================================
        # RESUMO
        # ==================================================

        logging.info(
            "-" * 60
        )

        logging.info(
            f"✅ Atividades magnéticas "
            f"construídas: "
            f"{construidas}; "
            f"inválidas: {invalidas}."
        )

        logging.info(
            f"🧮 Variáveis magnéticas: "
            f"{total_vars}."
        )

        logging.info(
            f"🔒 Bloqueios por "
            f"indisponibilidade: "
            f"{total_bloqueadas_indisp}."
        )

        logging.info(
            f"🔒 Bloqueios por PA/PV: "
            f"{total_bloqueadas_pa_pv}."
        )

        logging.info(
            f"🔒 Bloqueios por "
            f"atividade avulsa fixa: "
            f"{total_bloqueadas_avulsa_fixa}."
        )

        logging.info(
            f"🔗 Conflitos magnética x aula: "
            f"{total_conflitos_aula}."
        )

        logging.info(
            f"🔗 Conflitos magnética x "
            f"planejamento coletivo: "
            f"{total_conflitos_reuniao}."
        )

        logging.info(
            f"🔗 Conflitos magnética x "
            f"avulsa livre: "
            f"{total_conflitos_avulsa_livre}."
        )

        logging.info(
            f"🔗 Conflitos entre "
            f"magnéticas do mesmo professor: "
            f"{conflitos_entre_magneticas}."
        )

        logging.info(
            "=" * 60
            + "\n"
        )

        return construidas