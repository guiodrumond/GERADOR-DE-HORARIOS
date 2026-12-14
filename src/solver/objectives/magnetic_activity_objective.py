import logging
from itertools import combinations


class MagneticActivityObjective:
    """
    OBJETIVO DE ATRAÇÃO DAS ATIVIDADES MAGNÉTICAS

    V2:
    - trabalha somente com atividades magnéticas
      já construídas pela AtividadesMagneticasConstraint;
    - premia professores da MESMA atividade quando
      ocupam o MESMO slot;
    - usa pares de professores como unidade de atração;
    - premia adicionalmente a CONTINUIDADE quando
      o mesmo par permanece junto em dois períodos
      consecutivos do mesmo dia;
    - não cria obrigação de coincidência;
    - não cria obrigação de continuidade;
    - não altera a quantidade obrigatória de períodos
      magnéticos.

    ==================================================
    ATRAÇÃO
    ==================================================

    Se dois professores estão juntos em um slot:

        A = 1
        B = 1

    criamos:

        JUNTOS = A AND B

    e premiamos:

        JUNTOS * peso_coincidencia

    ==================================================
    CONTINUIDADE
    ==================================================

    Se o mesmo par está junto em dois períodos
    consecutivos do mesmo dia:

        JUNTOS_SEG_1 = 1
        JUNTOS_SEG_2 = 1

    criamos:

        CONT_SEG_1_2 =
            JUNTOS_SEG_1 AND JUNTOS_SEG_2

    e premiamos:

        CONT_SEG_1_2 * peso_continuidade

    Não existe continuidade entre:

        SEG_6 -> TER_1

    pois são dias diferentes.

    ==================================================
    EFEITO NÃO LINEAR
    ==================================================

    O mecanismo continua baseado em pares.

    Portanto:

        2 professores juntos = 1 par
        3 professores juntos = 3 pares
        4 professores juntos = 6 pares
        5 professores juntos = 10 pares
        6 professores juntos = 15 pares
        7 professores juntos = 21 pares

    Se esses mesmos professores permanecem juntos
    no período seguinte, os mesmos pares recebem
    também o prêmio de continuidade.
    """

    def __init__(
        self,
        model,
        objective_builder,
        magnetica_vars,
        magnetica_info,
        grupos_magneticos,
        peso_coincidencia=10,
        peso_continuidade=10,
    ):
        self.model = model

        self.objective_builder = (
            objective_builder
        )

        self.magnetica_vars = (
            magnetica_vars
            or {}
        )

        self.magnetica_info = (
            magnetica_info
            or {}
        )

        self.grupos_magneticos = (
            grupos_magneticos
            or {}
        )

        self.peso_coincidencia = int(
            peso_coincidencia
        )

        self.peso_continuidade = int(
            peso_continuidade
        )

        # ==================================================
        # COINCIDÊNCIAS
        # ==================================================
        #
        # {
        #     atividade: {
        #         slot_id: [
        #             {
        #                 "professor_a": "...",
        #                 "professor_b": "...",
        #                 "var": BoolVar,
        #             }
        #         ]
        #     }
        # }
        # ==================================================

        self.coincidencia_vars = {}

        # ==================================================
        # CONTINUIDADES
        # ==================================================
        #
        # {
        #     atividade: [
        #         {
        #             "professor_a": "...",
        #             "professor_b": "...",
        #             "slot_a": "SEG_1",
        #             "slot_b": "SEG_2",
        #             "var": BoolVar,
        #         }
        #     ]
        # }
        # ==================================================

        self.continuidade_vars = {}

    # ==================================================
    # APOIO
    # ==================================================

    @staticmethod
    def _norm(
        valor,
    ):
        if valor is None:
            return ""

        return (
            str(valor)
            .strip()
            .upper()
        )

    @staticmethod
    def _parse_slot(
        slot_id,
    ):
        try:
            dia, aula = str(
                slot_id
            ).split("_")

            return (
                dia.strip().upper(),
                int(
                    float(
                        aula
                    )
                ),
            )

        except (
            TypeError,
            ValueError,
        ):
            return (
                "",
                -1,
            )

    @classmethod
    def _chave_slot(
        cls,
        slot_id,
    ):
        ordem_dias = {
            "SEG": 1,
            "TER": 2,
            "QUA": 3,
            "QUI": 4,
            "SEX": 5,
        }

        dia, aula = cls._parse_slot(
            slot_id
        )

        return (
            ordem_dias.get(
                dia,
                99,
            ),
            aula,
        )

    @classmethod
    def _slots_consecutivos(
        cls,
        slot_a,
        slot_b,
    ):
        """
        Retorna True somente quando:

        - os dois slots pertencem ao mesmo dia;
        - a aula de B é exatamente a aula de A + 1.
        """

        dia_a, aula_a = (
            cls._parse_slot(
                slot_a
            )
        )

        dia_b, aula_b = (
            cls._parse_slot(
                slot_b
            )
        )

        if not dia_a or not dia_b:
            return False

        return (
            dia_a == dia_b
            and aula_b == aula_a + 1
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
            "🧲 OBJETIVO MAGNÉTICO"
        )

        logging.info(
            "=" * 60
        )

        if not self.magnetica_vars:

            logging.warning(
                "⚠️ Nenhuma variável magnética "
                "disponível para o objetivo."
            )

            logging.info(
                "=" * 60
                + "\n"
            )

            return 0

        if not self.grupos_magneticos:

            logging.warning(
                "⚠️ Nenhum campo magnético "
                "disponível para o objetivo."
            )

            logging.info(
                "=" * 60
                + "\n"
            )

            return 0

        total_termos_coincidencia = 0
        total_termos_continuidade = 0
        total_pares = 0

        # ==================================================
        # CAMPOS MAGNÉTICOS
        # ==================================================

        for (
            nome_grupo,
            indices,
        ) in sorted(
            self.grupos_magneticos.items()
        ):

            indices_validos = [
                indice
                for indice
                in indices
                if (
                    indice
                    in self.magnetica_vars
                    and indice
                    in self.magnetica_info
                )
            ]

            if len(
                indices_validos
            ) < 2:

                logging.info(
                    f"🧲 {nome_grupo}: "
                    f"menos de 2 atividades válidas; "
                    f"sem pares para premiar."
                )

                continue

            # ------------------------------------------
            # PROFESSORES DISTINTOS
            # ------------------------------------------

            por_professor = {}

            for indice in (
                indices_validos
            ):
                professor = self._norm(
                    self.magnetica_info[
                        indice
                    ].get(
                        "professor"
                    )
                )

                if not professor:
                    continue

                if professor in por_professor:

                    logging.warning(
                        f"⚠️ {nome_grupo}: "
                        f"professor {professor} aparece "
                        f"mais de uma vez no mesmo campo "
                        f"magnético. Será utilizada somente "
                        f"a primeira ocorrência no objetivo."
                    )

                    continue

                por_professor[
                    professor
                ] = indice

            professores = sorted(
                por_professor
            )

            if len(
                professores
            ) < 2:
                continue

            pares_grupo = list(
                combinations(
                    professores,
                    2,
                )
            )

            total_pares += len(
                pares_grupo
            )

            termos_coincidencia_grupo = 0
            termos_continuidade_grupo = 0

            self.coincidencia_vars[
                nome_grupo
            ] = {}

            self.continuidade_vars[
                nome_grupo
            ] = []

            # ==================================================
            # PARES DE PROFESSORES
            # ==================================================

            for (
                professor_a,
                professor_b,
            ) in pares_grupo:

                indice_a = (
                    por_professor[
                        professor_a
                    ]
                )

                indice_b = (
                    por_professor[
                        professor_b
                    ]
                )

                vars_a = (
                    self.magnetica_vars[
                        indice_a
                    ]
                )

                vars_b = (
                    self.magnetica_vars[
                        indice_b
                    ]
                )

                slots_comuns = sorted(
                    set(
                        vars_a
                    )
                    & set(
                        vars_b
                    ),
                    key=self._chave_slot,
                )

                # ======================================
                # COINCIDÊNCIAS DESTE PAR
                # ======================================
                #
                # Guardamos por slot para depois montar
                # a continuidade entre slots sucessivos.
                # ======================================

                juntos_por_slot = {}

                for slot_id in (
                    slots_comuns
                ):
                    var_a = (
                        vars_a[
                            slot_id
                        ]
                    )

                    var_b = (
                        vars_b[
                            slot_id
                        ]
                    )

                    # ==================================
                    # JUNTOS = A AND B
                    # ==================================

                    nome_var = (
                        f"mag_juntos_"
                        f"{indice_a}_"
                        f"{indice_b}_"
                        f"{slot_id}"
                    )

                    juntos = (
                        self.model.NewBoolVar(
                            nome_var
                        )
                    )

                    self.model.Add(
                        juntos
                        <= var_a
                    )

                    self.model.Add(
                        juntos
                        <= var_b
                    )

                    self.model.Add(
                        juntos
                        >= (
                            var_a
                            + var_b
                            - 1
                        )
                    )

                    juntos_por_slot[
                        slot_id
                    ] = juntos

                    # ==================================
                    # OBJETIVO DE COINCIDÊNCIA
                    # ==================================

                    self.objective_builder.add_term(
                        expression=juntos,
                        peso=(
                            self.peso_coincidencia
                        ),
                        descricao=(
                            f"MAGNETO "
                            f"{nome_grupo} "
                            f"{professor_a} + "
                            f"{professor_b} "
                            f"{slot_id}"
                        ),
                    )

                    # ==================================
                    # DIAGNÓSTICO
                    # ==================================

                    if (
                        slot_id
                        not in self.coincidencia_vars[
                            nome_grupo
                        ]
                    ):
                        self.coincidencia_vars[
                            nome_grupo
                        ][
                            slot_id
                        ] = []

                    self.coincidencia_vars[
                        nome_grupo
                    ][
                        slot_id
                    ].append(
                        {
                            "professor_a": professor_a,
                            "professor_b": professor_b,
                            "var": juntos,
                        }
                    )

                    total_termos_coincidencia += 1
                    termos_coincidencia_grupo += 1

                # ======================================
                # CONTINUIDADE DESTE PAR
                # ======================================

                slots_ordenados = sorted(
                    juntos_por_slot,
                    key=self._chave_slot,
                )

                for i in range(
                    len(
                        slots_ordenados
                    )
                    - 1
                ):
                    slot_a = (
                        slots_ordenados[
                            i
                        ]
                    )

                    slot_b = (
                        slots_ordenados[
                            i + 1
                        ]
                    )

                    if not self._slots_consecutivos(
                        slot_a,
                        slot_b,
                    ):
                        continue

                    juntos_a = (
                        juntos_por_slot[
                            slot_a
                        ]
                    )

                    juntos_b = (
                        juntos_por_slot[
                            slot_b
                        ]
                    )

                    # ==================================
                    # CONTINUA = JUNTOS_A AND JUNTOS_B
                    # ==================================

                    nome_cont = (
                        f"mag_cont_"
                        f"{indice_a}_"
                        f"{indice_b}_"
                        f"{slot_a}_"
                        f"{slot_b}"
                    )

                    continua = (
                        self.model.NewBoolVar(
                            nome_cont
                        )
                    )

                    self.model.Add(
                        continua
                        <= juntos_a
                    )

                    self.model.Add(
                        continua
                        <= juntos_b
                    )

                    self.model.Add(
                        continua
                        >= (
                            juntos_a
                            + juntos_b
                            - 1
                        )
                    )

                    self.objective_builder.add_term(
                        expression=continua,
                        peso=(
                            self.peso_continuidade
                        ),
                        descricao=(
                            f"MAGNETO CONT "
                            f"{nome_grupo} "
                            f"{professor_a} + "
                            f"{professor_b} "
                            f"{slot_a}-{slot_b}"
                        ),
                    )

                    self.continuidade_vars[
                        nome_grupo
                    ].append(
                        {
                            "professor_a": professor_a,
                            "professor_b": professor_b,
                            "slot_a": slot_a,
                            "slot_b": slot_b,
                            "var": continua,
                        }
                    )

                    total_termos_continuidade += 1
                    termos_continuidade_grupo += 1

            logging.info(
                f"🧲 {nome_grupo}: "
                f"{len(professores)} professor(es), "
                f"{len(pares_grupo)} par(es), "
                f"{termos_coincidencia_grupo} "
                f"termos de coincidência, "
                f"{termos_continuidade_grupo} "
                f"termos de continuidade."
            )

        # ==================================================
        # RESUMO
        # ==================================================

        logging.info(
            "-" * 60
        )

        logging.info(
            f"🧲 Pares magnéticos: "
            f"{total_pares}."
        )

        logging.info(
            f"🧲 Termos de coincidência: "
            f"{total_termos_coincidencia}."
        )

        logging.info(
            f"🧲 Termos de continuidade: "
            f"{total_termos_continuidade}."
        )

        logging.info(
            f"🧲 Peso por coincidência: "
            f"{self.peso_coincidencia}."
        )

        logging.info(
            f"🧲 Peso por continuidade: "
            f"{self.peso_continuidade}."
        )

        logging.info(
            "=" * 60
            + "\n"
        )

        return (
            total_termos_coincidencia
            + total_termos_continuidade
        )

    # ==================================================
    # RELATÓRIO PÓS-SOLVER
    # ==================================================

    def log_resultado(
        self,
        solver,
    ):
        logging.info(
            "=" * 60
        )

        logging.info(
            "🧲 RESULTADO DO MAGNETO"
        )

        logging.info(
            "=" * 60
        )

        if not self.grupos_magneticos:

            logging.info(
                "Nenhum grupo magnético disponível."
            )

            logging.info(
                "=" * 60
            )

            return

        total_pares_geral = 0
        total_continuidades_geral = 0

        total_pontos_coincidencia = 0
        total_pontos_continuidade = 0

        total_periodos = 0
        inconsistencias = 0

        # ==================================================
        # GRUPOS
        # ==================================================

        for (
            nome_grupo,
            indices,
        ) in sorted(
            self.grupos_magneticos.items()
        ):

            logging.info(
                "-" * 60
            )

            logging.info(
                f"🧲 {nome_grupo}"
            )

            por_professor = {}

            for indice in (
                indices
            ):
                if (
                    indice
                    not in self.magnetica_info
                    or indice
                    not in self.magnetica_vars
                ):
                    continue

                professor = self._norm(
                    self.magnetica_info[
                        indice
                    ].get(
                        "professor"
                    )
                )

                if not professor:
                    continue

                if professor in por_professor:
                    continue

                por_professor[
                    professor
                ] = indice

            professores = sorted(
                por_professor
            )

            total_professores = len(
                professores
            )

            # ------------------------------------------
            # OCUPAÇÃO POR SLOT
            # ------------------------------------------

            professores_por_slot = {}

            for professor in (
                professores
            ):
                indice = (
                    por_professor[
                        professor
                    ]
                )

                info = (
                    self.magnetica_info[
                        indice
                    ]
                )

                alvo = int(
                    info.get(
                        "aulas",
                        0,
                    )
                    or 0
                )

                slots_escolhidos = []

                for (
                    slot_id,
                    var,
                ) in (
                    self.magnetica_vars[
                        indice
                    ].items()
                ):

                    if solver.Value(
                        var
                    ) == 1:

                        slots_escolhidos.append(
                            slot_id
                        )

                        professores_por_slot.setdefault(
                            slot_id,
                            [],
                        ).append(
                            professor
                        )

                slots_escolhidos = sorted(
                    slots_escolhidos,
                    key=self._chave_slot,
                )

                total_periodos += len(
                    slots_escolhidos
                )

                if len(
                    slots_escolhidos
                ) != alvo:

                    inconsistencias += 1

                    logging.error(
                        f"❌ {professor}: "
                        f"alvo={alvo}, "
                        f"escolhidos="
                        f"{len(slots_escolhidos)}, "
                        f"slots={slots_escolhidos}"
                    )

            # ------------------------------------------
            # COINCIDÊNCIAS POR SLOT
            # ------------------------------------------

            resultados_slots = []

            pares_grupo = 0

            for (
                slot_id,
                professores_slot,
            ) in professores_por_slot.items():

                quantidade = len(
                    professores_slot
                )

                if quantidade < 2:
                    continue

                pares = (
                    quantidade
                    * (
                        quantidade
                        - 1
                    )
                    // 2
                )

                pares_grupo += pares

                resultados_slots.append(
                    (
                        slot_id,
                        quantidade,
                        pares,
                        sorted(
                            professores_slot
                        ),
                    )
                )

            resultados_slots.sort(
                key=lambda item: (
                    self._chave_slot(
                        item[0]
                    )
                )
            )

            if resultados_slots:

                for (
                    slot_id,
                    quantidade,
                    pares,
                    professores_slot,
                ) in resultados_slots:

                    logging.info(
                        f"🧲 {slot_id}: "
                        f"{quantidade}/"
                        f"{total_professores} "
                        f"professor(es), "
                        f"{pares} par(es), "
                        f"{', '.join(professores_slot)}"
                    )

                melhor_quantidade = max(
                    item[1]
                    for item
                    in resultados_slots
                )

                melhores = [
                    item
                    for item
                    in resultados_slots
                    if item[1]
                    == melhor_quantidade
                ]

                melhores_slots = [
                    item[0]
                    for item
                    in melhores
                ]

                logging.info(
                    f"🎯 Melhor concentração: "
                    f"{melhor_quantidade}/"
                    f"{total_professores} "
                    f"professores em "
                    f"{', '.join(melhores_slots)}."
                )

            else:

                logging.warning(
                    "⚠️ Nenhum slot teve "
                    "2 ou mais professores juntos."
                )

            # ------------------------------------------
            # VALIDA COINCIDÊNCIAS
            # ------------------------------------------

            pares_vars = 0

            for (
                _slot_id,
                registros,
            ) in (
                self.coincidencia_vars.get(
                    nome_grupo,
                    {},
                ).items()
            ):

                for registro in (
                    registros
                ):

                    if solver.Value(
                        registro[
                            "var"
                        ]
                    ) == 1:

                        pares_vars += 1

            if pares_vars != pares_grupo:

                logging.error(
                    f"❌ Divergência no Magneto "
                    f"'{nome_grupo}': "
                    f"pares por ocupação="
                    f"{pares_grupo}, "
                    f"pares por BoolVars="
                    f"{pares_vars}."
                )

            # ------------------------------------------
            # CONTINUIDADES REALIZADAS
            # ------------------------------------------

            continuidades_grupo = []

            for registro in (
                self.continuidade_vars.get(
                    nome_grupo,
                    [],
                )
            ):

                if solver.Value(
                    registro[
                        "var"
                    ]
                ) != 1:
                    continue

                continuidades_grupo.append(
                    registro
                )

            total_cont_grupo = len(
                continuidades_grupo
            )

            if continuidades_grupo:

                # Agrupa por sequência de slots.
                sequencias = {}

                for registro in (
                    continuidades_grupo
                ):
                    chave = (
                        registro[
                            "slot_a"
                        ],
                        registro[
                            "slot_b"
                        ],
                    )

                    sequencias.setdefault(
                        chave,
                        [],
                    ).append(
                        registro
                    )

                for (
                    (
                        slot_a,
                        slot_b,
                    ),
                    registros,
                ) in sorted(
                    sequencias.items(),
                    key=lambda item: (
                        self._chave_slot(
                            item[0][0]
                        )
                    ),
                ):

                    pares_cont = len(
                        registros
                    )

                    professores_cont = set()

                    for registro in (
                        registros
                    ):
                        professores_cont.add(
                            registro[
                                "professor_a"
                            ]
                        )

                        professores_cont.add(
                            registro[
                                "professor_b"
                            ]
                        )

                    logging.info(
                        f"🔗 {slot_a}-{slot_b}: "
                        f"{len(professores_cont)} "
                        f"professor(es) envolvidos, "
                        f"{pares_cont} par(es) "
                        f"contínuo(s)."
                    )

            pontos_coincidencia_grupo = (
                pares_grupo
                * self.peso_coincidencia
            )

            pontos_continuidade_grupo = (
                total_cont_grupo
                * self.peso_continuidade
            )

            total_pares_geral += (
                pares_grupo
            )

            total_continuidades_geral += (
                total_cont_grupo
            )

            total_pontos_coincidencia += (
                pontos_coincidencia_grupo
            )

            total_pontos_continuidade += (
                pontos_continuidade_grupo
            )

            logging.info(
                f"📊 {nome_grupo}: "
                f"{pares_grupo} coincidência(s) "
                f"de pares, "
                f"{total_cont_grupo} "
                f"continuidade(s) de pares."
            )

        # ==================================================
        # RESUMO GERAL
        # ==================================================

        logging.info(
            "=" * 60
        )

        logging.info(
            f"🧲 Períodos magnéticos escolhidos: "
            f"{total_periodos}."
        )

        logging.info(
            f"🧲 Coincidências de pares: "
            f"{total_pares_geral}."
        )

        logging.info(
            f"🔗 Continuidades de pares: "
            f"{total_continuidades_geral}."
        )

        logging.info(
            f"🧲 Pontos de coincidência: "
            f"{total_pontos_coincidencia}."
        )

        logging.info(
            f"🔗 Pontos de continuidade: "
            f"{total_pontos_continuidade}."
        )

        logging.info(
            f"🧲 Pontuação magnética total: "
            f"{total_pontos_coincidencia + total_pontos_continuidade}."
        )

        if inconsistencias:

            logging.error(
                f"❌ Atividades magnéticas com "
                f"quantidade incorreta: "
                f"{inconsistencias}."
            )

        else:

            logging.info(
                "✅ Todas as atividades magnéticas "
                "atingiram exatamente a quantidade "
                "de períodos solicitada."
            )

        logging.info(
            "=" * 60
        )