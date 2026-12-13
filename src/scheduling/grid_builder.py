import logging

from src.scheduling.grid_models import Grid
from src.domain.matchers import PlanejamentoMatcher


class GridBuilder:

    def __init__(
        self,
        schedule,
        solver=None,
        base=None,
        reuniao_vars=None,
        variables=None,
        a_definir_vars=None,
    ):
        self.schedule = schedule
        self.solver = solver
        self.base = base
        self.reuniao_vars = reuniao_vars
        self.variables = variables or {}

        # A DEFINIR é decidido pelo Solver.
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
    # BUILD
    # ==================================================

    def build(
        self,
    ):

        grid = Grid()

        # ==================================================
        # 1. AULAS NORMAIS DAS TURMAS
        # ==================================================

        for (
            turma,
            agenda,
        ) in (
            self.schedule.data.items()
        ):

            for (
                dia_aula,
                entry,
            ) in agenda.items():

                dia, aula = dia_aula

                grid.set(
                    turma=turma,
                    dia=dia,
                    aula=aula,
                    texto=entry.componente,
                    bloco_id=entry.bloco_id,
                    professor=entry.professor,
                )

        # ==================================================
        # 2. PLANEJAMENTOS COLETIVOS
        # ==================================================

        if (
            self.solver
            and self.reuniao_vars
            and self.base
        ):

            matcher = (
                PlanejamentoMatcher(
                    self.base
                )
            )

            for (
                nome_plan,
                slots_dict,
            ) in (
                self.reuniao_vars.items()
            ):

                plan = next(
                    (
                        p
                        for p
                        in self.base.planejamentos
                        if p.nome
                        == nome_plan
                    ),
                    None,
                )

                if not plan:
                    continue

                profs_envolvidos = (
                    matcher
                    .filtrar_professores(
                        plan
                    )
                )

                if not profs_envolvidos:
                    continue

                for (
                    slot_id,
                    var,
                ) in slots_dict.items():

                    if (
                        self.solver.Value(
                            var
                        )
                        != 1
                    ):

                        continue

                    dia, aula_str = (
                        slot_id.split(
                            "_"
                        )
                    )

                    aula = int(
                        float(
                            aula_str
                        )
                    )

                    for prof in (
                        profs_envolvidos
                    ):

                        turma_virtual = (
                            f"PLAN_"
                            f"{nome_plan}_"
                            f"{prof.replace(' ', '_')}"
                        )

                        try:

                            grid.set(
                                turma=turma_virtual,
                                dia=dia,
                                aula=aula,
                                texto=nome_plan,
                                bloco_id="PLANEJAMENTO",
                                professor=prof,
                            )

                        except Exception as e:

                            logging.error(
                                f"❌ Erro ao injetar "
                                f"{nome_plan} para "
                                f"{prof} no grid: {e}"
                            )

        # ==================================================
        # 3. PA / PV AUTOMÁTICOS
        # ==================================================

        if self.base:

            logging.info(
                "\n"
                + "=" * 50
            )

            logging.info(
                "🔍 INICIANDO MAPEAMENTO "
                "DE PA/PV VIRTUAIS"
            )

            logging.info(
                "=" * 50
            )

            projetos = {}

            for rest in (
                self.base.restricoes
            ):

                regra = str(
                    rest.regra
                ).strip().upper()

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

                prop = "_".join(
                    partes[2:]
                )

                if ano not in projetos:

                    projetos[
                        ano
                    ] = {}

                if tipo not in (
                    projetos[
                        ano
                    ]
                ):

                    projetos[
                        ano
                    ][
                        tipo
                    ] = {}

                projetos[
                    ano
                ][
                    tipo
                ][
                    prop
                ] = rest.valor

            for prof in (
                self.base.professores
            ):

                anos_atuacao = getattr(
                    prof,
                    "anos_atuacao",
                    None,
                )

                if anos_atuacao is None:
                    continue

                val_anos = (
                    str(
                        anos_atuacao
                    )
                    .lower()
                    .strip()
                )

                if val_anos in [
                    "nan",
                    "none",
                    "",
                ]:

                    continue

                anos_prof = []

                for ano in str(
                    anos_atuacao
                ).split(","):

                    ano_limpo = (
                        ano.strip()
                    )

                    if ano_limpo.endswith(
                        ".0"
                    ):

                        ano_limpo = (
                            ano_limpo[:-2]
                        )

                    anos_prof.append(
                        ano_limpo
                    )

                for ano in (
                    anos_prof
                ):

                    if (
                        ano
                        not in projetos
                    ):

                        continue

                    for (
                        tipo,
                        props,
                    ) in (
                        projetos[
                            ano
                        ].items()
                    ):

                        dia = (
                            props.get(
                                "DIA"
                            )
                        )

                        aula_ini = (
                            props.get(
                                "AULA_INICIAL"
                            )
                        )

                        aula_fim = (
                            props.get(
                                "AULA_FINAL"
                            )
                        )

                        if (
                            not dia
                            or aula_ini
                            is None
                            or aula_fim
                            is None
                        ):

                            logging.warning(
                                f" ⚠️ ERRO: "
                                f"Faltam dados na "
                                f"restrição para "
                                f"{tipo}_{ano}. "
                                f"Lidos: {props}"
                            )

                            continue

                        dia = (
                            str(
                                dia
                            )
                            .strip()
                            .upper()
                        )

                        for aula in range(
                            int(
                                float(
                                    aula_ini
                                )
                            ),
                            int(
                                float(
                                    aula_fim
                                )
                            )
                            + 1,
                        ):

                            turma_chave = (
                                f"PROJ_"
                                f"{tipo}_"
                                f"{ano}_"
                                f"{prof.nome.replace(' ', '_')}"
                            )

                            # ----------------------------------
                            # CHECAGEM DEFENSIVA
                            # ----------------------------------
                            #
                            # A CargaHorariaConstraint já deve
                            # ter bloqueado matematicamente
                            # qualquer aula/reunião/ADEF sobre
                            # PA/PV.
                            #
                            # Aqui apenas auditamos o resultado.
                            # ----------------------------------

                            slot_ocupado_prof = (
                                False
                            )

                            conflito = None

                            for t in (
                                grid.turmas()
                            ):

                                cel = (
                                    grid.get(
                                        t,
                                        dia,
                                        aula,
                                    )
                                )

                                if (
                                    cel
                                    and
                                    cel.professor
                                    == prof.nome
                                ):

                                    slot_ocupado_prof = (
                                        True
                                    )

                                    conflito = (
                                        cel
                                    )

                                    break

                            if (
                                not
                                slot_ocupado_prof
                            ):

                                grid.set(
                                    turma=turma_chave,
                                    dia=dia,
                                    aula=aula,
                                    texto=tipo,
                                    bloco_id="PROJETO",
                                    professor=prof.nome,
                                )

                            else:

                                logging.error(
                                    f"❌ INCONSISTÊNCIA "
                                    f"PA/PV: "
                                    f"{prof.nome} em "
                                    f"{dia}_{aula} já "
                                    f"possui "
                                    f"'{conflito.texto}'."
                                )

            logging.info(
                "=" * 50
                + "\n"
            )

        # ==================================================
        # 4. ATIVIDADES AVULSAS
        # ==================================================

        if (
            self.base
            and hasattr(
                self.base,
                "atividades_avulsas",
            )
            and self.base
            .atividades_avulsas
        ):

            logging.info(
                "\n"
                + "=" * 50
            )

            logging.info(
                "🔍 INICIANDO MAPEAMENTO "
                "DE ATIVIDADES AVULSAS"
            )

            logging.info(
                "=" * 50
            )

            for ativ in (
                self.base
                .atividades_avulsas
            ):

                prof_nome = (
                    ativ.professor
                )

                texto_ativ = getattr(
                    ativ,
                    "atividade",
                    getattr(
                        ativ,
                        "nome",
                        "ATIVIDADE",
                    ),
                )

                dia = (
                    str(
                        ativ.dia
                    )
                    .strip()
                    .upper()
                )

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

                    for aula in range(
                        a_ini,
                        a_fim + 1,
                    ):

                        turma_virtual = (
                            f"ATIV_"
                            f"{str(texto_ativ).replace(' ', '_')}_"
                            f"{prof_nome.replace(' ', '_')}"
                        )

                        # ----------------------------------
                        # CHECAGEM DEFENSIVA
                        # ----------------------------------

                        conflito = None

                        for t in (
                            grid.turmas()
                        ):

                            cel = grid.get(
                                t,
                                dia,
                                aula,
                            )

                            if (
                                cel
                                and cel.professor
                                == prof_nome
                            ):

                                conflito = (
                                    cel
                                )

                                break

                        if conflito:

                            logging.error(
                                f"❌ INCONSISTÊNCIA "
                                f"DE ATIVIDADE: "
                                f"{prof_nome} em "
                                f"{dia}_{aula} já "
                                f"possui "
                                f"'{conflito.texto}'."
                            )

                            continue

                        grid.set(
                            turma=turma_virtual,
                            dia=dia,
                            aula=aula,
                            texto=texto_ativ,
                            bloco_id="ATIVIDADE",
                            professor=prof_nome,
                        )

                except Exception as e:

                    logging.error(
                        f"❌ Erro ao injetar "
                        f"{texto_ativ} para "
                        f"{prof_nome}: {e}"
                    )

            logging.info(
                "=" * 50
                + "\n"
            )

        # ==================================================
        # 5. A DEFINIR
        # ==================================================
        #
        # A DEFINIR NÃO é calculado aqui.
        #
        # A posição e a quantidade são definidas
        # pelo Solver por meio da
        # CargaHorariaConstraint.
        #
        # O GridBuilder somente materializa no Grid
        # as BoolVars A DEFINIR escolhidas.
        # ==================================================

        if (
            self.solver
            and self.a_definir_vars
        ):

            logging.info(
                "\n"
                + "=" * 50
            )

            logging.info(
                "🔍 INICIANDO MAPEAMENTO "
                "'A DEFINIR' (SOLVER)"
            )

            logging.info(
                "=" * 50
            )

            total_adef = 0

            for (
                prof,
                slots_dict,
            ) in (
                self.a_definir_vars
                .items()
            ):

                quantidade_prof = 0

                for (
                    slot_id,
                    var_adef,
                ) in (
                    slots_dict.items()
                ):

                    if (
                        self.solver.Value(
                            var_adef
                        )
                        != 1
                    ):

                        continue

                    dia, aula_str = (
                        slot_id.split(
                            "_"
                        )
                    )

                    dia = (
                        str(
                            dia
                        )
                        .strip()
                        .upper()
                    )

                    aula = int(
                        float(
                            aula_str
                        )
                    )

                    turma_virtual = (
                        f"ADEF_"
                        f"{prof.replace(' ', '_')}"
                    )

                    # ----------------------------------
                    # CHECAGEM DEFENSIVA
                    # ----------------------------------

                    conflito = None

                    for turma_existente in (
                        grid.turmas()
                    ):

                        cel = grid.get(
                            turma_existente,
                            dia,
                            aula,
                        )

                        if (
                            cel
                            and cel.professor
                            == prof
                        ):

                            conflito = (
                                cel
                            )

                            break

                    if conflito:

                        logging.error(
                            f"❌ INCONSISTÊNCIA: "
                            f"A DEFINIR escolhido "
                            f"pelo Solver para "
                            f"{prof} em "
                            f"{dia}_{aula}, "
                            f"mas o Grid já contém "
                            f"'{conflito.texto}' "
                            f"para o mesmo professor."
                        )

                        continue

                    try:

                        grid.set(
                            turma=turma_virtual,
                            dia=dia,
                            aula=aula,
                            texto="A DEFINIR",
                            bloco_id="A_DEFINIR",
                            professor=prof,
                        )

                        quantidade_prof += 1

                        total_adef += 1

                    except Exception as e:

                        logging.error(
                            f"❌ Erro ao "
                            f"materializar "
                            f"A DEFINIR para "
                            f"{prof} em "
                            f"{dia}_{aula}: {e}"
                        )

                if (
                    quantidade_prof
                    > 0
                ):

                    logging.info(
                        f"👨🏫 {prof}: "
                        f"{quantidade_prof} "
                        f"slot(s) A DEFINIR "
                        f"definidos pelo Solver."
                    )

            logging.info(
                f"✅ Total de slots "
                f"A DEFINIR "
                f"materializados: "
                f"{total_adef}"
            )

            logging.info(
                "=" * 50
                + "\n"
            )

        # ==================================================
        # 6. INDISPONIBILIDADE
        # ==================================================
        #
        # A indisponibilidade entra por ÚLTIMO.
        #
        # Ela:
        #
        # - NÃO consome CH;
        # - NÃO conta como atividade;
        # - NÃO substitui nenhum dado do Solver;
        # - serve exclusivamente para visualização
        #   na grade do professor.
        #
        # Texto exibido:
        #
        #     -------
        #
        # bloco_id:
        #
        #     INDISPONIVEL
        #
        # Como é materializada por último, qualquer
        # ocupação encontrada nesse slot denuncia uma
        # inconsistência entre a disponibilidade e o
        # horário produzido.
        # ==================================================

        if (
            self.base
            and getattr(
                self.base,
                "disponibilidade",
                None,
            )
        ):

            logging.info(
                "\n"
                + "=" * 50
            )

            logging.info(
                "🔒 INICIANDO MAPEAMENTO "
                "DE INDISPONIBILIDADES"
            )

            logging.info(
                "=" * 50
            )

            total_indisponiveis = 0

            total_conflitos = 0

            disponibilidade = (
                self.base
                .disponibilidade
                or {}
            )

            for (
                prof,
                slots,
            ) in (
                disponibilidade.items()
            ):

                if not prof:
                    continue

                if not slots:
                    continue

                prof_nome = (
                    str(
                        prof
                    )
                    .strip()
                )

                if (
                    not prof_nome
                ):

                    continue

                for slot_id in (
                    slots
                ):

                    try:

                        dia, aula_str = (
                            str(
                                slot_id
                            )
                            .strip()
                            .upper()
                            .split("_")
                        )

                        aula = int(
                            float(
                                aula_str
                            )
                        )

                    except (
                        ValueError,
                        TypeError,
                    ):

                        logging.error(
                            f"❌ Slot de "
                            f"indisponibilidade "
                            f"inválido para "
                            f"{prof_nome}: "
                            f"{slot_id}"
                        )

                        continue

                    # ----------------------------------
                    # CHECAGEM DEFENSIVA
                    # ----------------------------------
                    #
                    # Nesse ponto nenhuma atividade
                    # deveria existir para o professor
                    # porque:
                    #
                    # - TeacherAvailabilityConstraint
                    #   bloqueia aulas;
                    #
                    # - CargaHorariaConstraint
                    #   bloqueia A DEFINIR;
                    #
                    # - planejamento/alocações fixas
                    #   também devem respeitar os
                    #   bloqueios existentes.
                    # ----------------------------------

                    conflito = None

                    for turma_existente in (
                        grid.turmas()
                    ):

                        cel = grid.get(
                            turma_existente,
                            dia,
                            aula,
                        )

                        if (
                            cel
                            and cel.professor
                            == prof_nome
                        ):

                            conflito = (
                                cel
                            )

                            break

                    if conflito:

                        total_conflitos += 1

                        logging.error(
                            f"❌ INCONSISTÊNCIA DE "
                            f"INDISPONIBILIDADE: "
                            f"{prof_nome} está "
                            f"indisponível em "
                            f"{dia}_{aula}, "
                            f"mas o Grid contém "
                            f"'{conflito.texto}' "
                            f"(bloco "
                            f"{conflito.bloco_id})."
                        )

                        # Não sobrescreve a atividade.
                        #
                        # Assim conseguimos enxergar
                        # no Excel o horário realmente
                        # produzido e temos o erro
                        # explícito no log.
                        continue

                    turma_virtual = (
                        f"INDISP_"
                        f"{prof_nome.replace(' ', '_')}"
                    )

                    try:

                        grid.set(
                            turma=turma_virtual,
                            dia=dia,
                            aula=aula,
                            texto="-------",
                            bloco_id="INDISPONIVEL",
                            professor=prof_nome,
                        )

                        total_indisponiveis += 1

                    except Exception as e:

                        logging.error(
                            f"❌ Erro ao "
                            f"materializar "
                            f"indisponibilidade "
                            f"para {prof_nome} em "
                            f"{dia}_{aula}: {e}"
                        )

            logging.info(
                f"✅ Indisponibilidades "
                f"materializadas: "
                f"{total_indisponiveis}"
            )

            if (
                total_conflitos
                > 0
            ):

                logging.error(
                    f"❌ Conflitos encontrados "
                    f"em slots indisponíveis: "
                    f"{total_conflitos}"
                )

            else:

                logging.info(
                    "✅ Nenhuma ocupação "
                    "encontrada sobre "
                    "indisponibilidade."
                )

            logging.info(
                "=" * 50
                + "\n"
            )

        return grid