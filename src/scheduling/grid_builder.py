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
        atividade_vars=None,
        atividade_info=None,
        magnetica_vars=None,
        magnetica_info=None,
    ):
        self.schedule = schedule
        self.solver = solver
        self.base = base
        self.reuniao_vars = reuniao_vars
        self.variables = variables or {}

        # ==================================================
        # A DEFINIR
        # ==================================================
        #
        # {
        #     "ADONIAS": {
        #         "SEG_1": BoolVar,
        #         ...
        #     }
        # }
        # ==================================================

        self.a_definir_vars = (
            a_definir_vars
            or {}
        )

        # ==================================================
        # ATIVIDADES AVULSAS LIVRES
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
        # Cada BoolVar representa o INÍCIO da atividade.
        #
        # atividade_info:
        #
        # {
        #     indice_atividade: {
        #         "professor": "...",
        #         "atividade": "...",
        #         "aulas": 2,
        #         "fixa": False,
        #         ...
        #     }
        # }
        # ==================================================

        self.atividade_vars = (
            atividade_vars
            or {}
        )

        self.atividade_info = (
            atividade_info
            or {}
        )

        # ==================================================
        # ATIVIDADES MAGNÉTICAS
        # ==================================================
        #
        # magnetica_vars:
        #
        # {
        #     indice_atividade: {
        #         "SEG_1": BoolVar,
        #         "SEG_2": BoolVar,
        #         ...
        #     }
        # }
        #
        # Cada BoolVar representa DIRETAMENTE a ocupação
        # daquele slot pela atividade magnética.
        #
        # Diferentemente da atividade avulsa livre:
        #
        # - não representa início de janela;
        # - não precisamos projetar duração;
        # - cada BoolVar = 1 corresponde a um período
        #   efetivamente ocupado.
        #
        # magnetica_info:
        #
        # {
        #     indice_atividade: {
        #         "professor": "...",
        #         "atividade": "...",
        #         "aulas": 6,
        #         ...
        #     }
        # }
        # ==================================================

        self.magnetica_vars = (
            magnetica_vars
            or {}
        )

        self.magnetica_info = (
            magnetica_info
            or {}
        )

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
    def _clean_slot(
        dia,
        aula,
    ):
        return (
            f"{str(dia).strip().upper()}_"
            f"{int(float(aula))}"
        )

    def _buscar_conflito_professor(
        self,
        grid,
        professor,
        dia,
        aula,
    ):
        """
        Procura qualquer ocupação já materializada
        para o professor naquele slot.
        """

        professor_norm = (
            self._norm(
                professor
            )
        )

        for turma in (
            grid.turmas()
        ):
            cel = grid.get(
                turma,
                dia,
                aula,
            )

            if not cel:
                continue

            if (
                self._norm(
                    cel.professor
                )
                == professor_norm
            ):
                return cel

        return None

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

                            conflito = (
                                self._buscar_conflito_professor(
                                    grid=grid,
                                    professor=prof.nome,
                                    dia=dia,
                                    aula=aula,
                                )
                            )

                            if not conflito:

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
        #
        # Existem dois tipos:
        #
        # FIXA
        #
        # A posição veio da planilha.
        #
        # LIVRE
        #
        # A posição de início foi escolhida pelo Solver.
        #
        # Em ambos os casos o Grid recebe todos os slots
        # ocupados pela duração da atividade.
        # ==================================================

        if (
            self.base
            and getattr(
                self.base,
                "atividades_avulsas",
                None,
            )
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

            total_fixas = 0
            total_livres = 0
            total_slots = 0
            total_conflitos = 0

            # ==================================================
            # 4A. ATIVIDADES FIXAS
            # ==================================================

            for (
                indice,
                ativ,
            ) in enumerate(
                self.base
                .atividades_avulsas
            ):
                if not getattr(
                    ativ,
                    "fixa",
                    False,
                ):
                    continue

                prof_nome = str(
                    ativ.professor
                ).strip()

                texto_ativ = str(
                    getattr(
                        ativ,
                        "atividade",
                        "ATIVIDADE",
                    )
                ).strip()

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

                    tamanho = int(
                        float(
                            ativ.aulas
                        )
                    )

                    a_fim = (
                        a_ini
                        + tamanho
                        - 1
                    )

                except (
                    TypeError,
                    ValueError,
                ) as e:

                    logging.error(
                        f"❌ Erro ao "
                        f"materializar atividade "
                        f"fixa '{texto_ativ}' "
                        f"para {prof_nome}: {e}"
                    )

                    continue

                turma_virtual = (
                    f"ATIV_FIXA_"
                    f"{indice}_"
                    f"{texto_ativ.replace(' ', '_')}_"
                    f"{prof_nome.replace(' ', '_')}"
                )

                slots_ok = 0

                for aula in range(
                    a_ini,
                    a_fim + 1,
                ):
                    conflito = (
                        self._buscar_conflito_professor(
                            grid=grid,
                            professor=prof_nome,
                            dia=dia,
                            aula=aula,
                        )
                    )

                    if conflito:

                        total_conflitos += 1

                        logging.error(
                            f"❌ INCONSISTÊNCIA "
                            f"DE ATIVIDADE FIXA: "
                            f"{prof_nome} em "
                            f"{dia}_{aula} já "
                            f"possui "
                            f"'{conflito.texto}' "
                            f"(bloco "
                            f"{conflito.bloco_id})."
                        )

                        continue

                    try:
                        grid.set(
                            turma=turma_virtual,
                            dia=dia,
                            aula=aula,
                            texto=texto_ativ,
                            bloco_id="ATIVIDADE",
                            professor=prof_nome,
                        )

                        total_slots += 1
                        slots_ok += 1

                    except Exception as e:

                        logging.error(
                            f"❌ Erro ao injetar "
                            f"{texto_ativ} para "
                            f"{prof_nome} em "
                            f"{dia}_{aula}: {e}"
                        )

                total_fixas += 1

                logging.info(
                    f"📌 {prof_nome}: "
                    f"'{texto_ativ}' fixa em "
                    f"{dia}_{a_ini}-{a_fim}, "
                    f"{slots_ok} slot(s) "
                    f"materializados."
                )

            # ==================================================
            # 4B. ATIVIDADES LIVRES
            # ==================================================

            if (
                self.solver
                and self.atividade_vars
                and self.atividade_info
            ):
                for (
                    indice,
                    slots_inicio,
                ) in (
                    self.atividade_vars.items()
                ):
                    info = (
                        self.atividade_info.get(
                            indice
                        )
                    )

                    if not info:
                        logging.error(
                            f"❌ Atividade livre "
                            f"{indice} possui variáveis, "
                            f"mas não possui "
                            f"atividade_info."
                        )

                        continue

                    if info.get(
                        "fixa"
                    ):
                        continue

                    professor = str(
                        info.get(
                            "professor",
                            "",
                        )
                    ).strip()

                    atividade = str(
                        info.get(
                            "atividade",
                            "ATIVIDADE",
                        )
                    ).strip()

                    try:
                        tamanho = int(
                            float(
                                info.get(
                                    "aulas",
                                    0,
                                )
                            )
                        )

                    except (
                        TypeError,
                        ValueError,
                    ):
                        logging.error(
                            f"❌ Duração inválida "
                            f"da atividade livre "
                            f"'{atividade}' de "
                            f"{professor}."
                        )

                        continue

                    if tamanho <= 0:
                        logging.error(
                            f"❌ Duração inválida "
                            f"da atividade livre "
                            f"'{atividade}' de "
                            f"{professor}: "
                            f"{tamanho}."
                        )

                        continue

                    slot_escolhido = None

                    for (
                        slot_inicio,
                        var,
                    ) in (
                        slots_inicio.items()
                    ):
                        if (
                            self.solver.Value(
                                var
                            )
                            == 1
                        ):
                            if (
                                slot_escolhido
                                is not None
                            ):
                                logging.error(
                                    f"❌ MAIS DE UMA "
                                    f"JANELA escolhida para "
                                    f"atividade livre "
                                    f"'{atividade}' de "
                                    f"{professor}."
                                )

                            slot_escolhido = (
                                slot_inicio
                            )

                    if (
                        slot_escolhido
                        is None
                    ):
                        logging.error(
                            f"❌ Nenhuma janela "
                            f"escolhida para "
                            f"atividade livre "
                            f"'{atividade}' de "
                            f"{professor}."
                        )

                        continue

                    try:
                        dia, aula_str = (
                            str(
                                slot_escolhido
                            )
                            .strip()
                            .upper()
                            .split("_")
                        )

                        aula_inicial = int(
                            float(
                                aula_str
                            )
                        )

                    except (
                        TypeError,
                        ValueError,
                    ):
                        logging.error(
                            f"❌ Slot escolhido "
                            f"inválido para "
                            f"'{atividade}' de "
                            f"{professor}: "
                            f"{slot_escolhido}."
                        )

                        continue

                    aula_final = (
                        aula_inicial
                        + tamanho
                        - 1
                    )

                    turma_virtual = (
                        f"ATIV_LIVRE_"
                        f"{indice}_"
                        f"{atividade.replace(' ', '_')}_"
                        f"{professor.replace(' ', '_')}"
                    )

                    slots_ok = 0

                    for aula in range(
                        aula_inicial,
                        aula_final + 1,
                    ):
                        conflito = (
                            self._buscar_conflito_professor(
                                grid=grid,
                                professor=professor,
                                dia=dia,
                                aula=aula,
                            )
                        )

                        if conflito:

                            total_conflitos += 1

                            logging.error(
                                f"❌ INCONSISTÊNCIA "
                                f"DE ATIVIDADE LIVRE: "
                                f"{professor} em "
                                f"{dia}_{aula} já "
                                f"possui "
                                f"'{conflito.texto}' "
                                f"(bloco "
                                f"{conflito.bloco_id})."
                            )

                            continue

                        try:
                            grid.set(
                                turma=turma_virtual,
                                dia=dia,
                                aula=aula,
                                texto=atividade,
                                bloco_id="ATIVIDADE",
                                professor=professor,
                            )

                            slots_ok += 1
                            total_slots += 1

                        except Exception as e:

                            logging.error(
                                f"❌ Erro ao "
                                f"materializar "
                                f"atividade livre "
                                f"'{atividade}' de "
                                f"{professor} em "
                                f"{dia}_{aula}: {e}"
                            )

                    total_livres += 1

                    logging.info(
                        f"🧩 {professor}: "
                        f"'{atividade}' escolhida "
                        f"pelo Solver em "
                        f"{dia}_{aula_inicial}"
                        f"-{aula_final}, "
                        f"{slots_ok} slot(s) "
                        f"materializados."
                    )

            logging.info(
                f"✅ Atividades avulsas "
                f"materializadas: "
                f"{total_fixas} fixa(s), "
                f"{total_livres} livre(s), "
                f"{total_slots} slot(s)."
            )

            if (
                total_conflitos
                > 0
            ):
                logging.error(
                    f"❌ Conflitos encontrados "
                    f"na materialização de "
                    f"atividades avulsas: "
                    f"{total_conflitos}"
                )

            else:

                logging.info(
                    "✅ Nenhum conflito "
                    "encontrado nas "
                    "atividades avulsas."
                )

            logging.info(
                "=" * 50
                + "\n"
            )

        # ==================================================
        # 5. ATIVIDADES MAGNÉTICAS
        # ==================================================
        #
        # A atividade magnética é uma ocupação real
        # da jornada do professor.
        #
        # Cada BoolVar magnética representa diretamente
        # um período ocupado.
        #
        # Portanto:
        #
        # MAGNETICA(slot) = 1
        #
        # significa que aquele professor realiza a
        # atividade magnética naquele slot.
        #
        # Não existe projeção de duração aqui.
        #
        # Exemplo:
        #
        # NATHALIA LUIZA
        # ARTIC PLAN 1 ANO
        #
        # SEG_1 = 1
        # SEG_2 = 1
        # QUA_5 = 1
        #
        # gera três ocupações distintas no Grid.
        #
        # A quantidade total de períodos já foi
        # garantida pela AtividadesMagneticasConstraint.
        # ==================================================

        if (
            self.solver
            and self.magnetica_vars
            and self.magnetica_info
        ):
            logging.info(
                "\n"
                + "=" * 50
            )

            logging.info(
                "🧲 INICIANDO MAPEAMENTO "
                "DE ATIVIDADES MAGNÉTICAS"
            )

            logging.info(
                "=" * 50
            )

            total_atividades_magneticas = 0
            total_slots_magneticos = 0
            total_conflitos_magneticos = 0
            total_inconsistencias_quantidade = 0

            for (
                indice,
                slots_dict,
            ) in (
                self.magnetica_vars.items()
            ):
                info = (
                    self.magnetica_info.get(
                        indice
                    )
                )

                if not info:
                    logging.error(
                        f"❌ Atividade magnética "
                        f"{indice} possui variáveis, "
                        f"mas não possui "
                        f"magnetica_info."
                    )

                    continue

                professor = str(
                    info.get(
                        "professor",
                        "",
                    )
                ).strip()

                atividade = str(
                    info.get(
                        "atividade",
                        "ATIVIDADE MAGNÉTICA",
                    )
                ).strip()

                try:
                    alvo = int(
                        float(
                            info.get(
                                "aulas",
                                0,
                            )
                        )
                    )

                except (
                    TypeError,
                    ValueError,
                ):
                    alvo = 0

                if not professor:
                    logging.error(
                        f"❌ Atividade magnética "
                        f"{indice} sem professor."
                    )

                    continue

                if not atividade:
                    atividade = (
                        "ATIVIDADE MAGNÉTICA"
                    )

                turma_virtual = (
                    f"MAGNETICA_"
                    f"{indice}_"
                    f"{atividade.replace(' ', '_')}_"
                    f"{professor.replace(' ', '_')}"
                )

                slots_escolhidos = []

                for (
                    slot_id,
                    var_magnetica,
                ) in (
                    slots_dict.items()
                ):
                    if (
                        self.solver.Value(
                            var_magnetica
                        )
                        != 1
                    ):
                        continue

                    slots_escolhidos.append(
                        slot_id
                    )

                # ------------------------------------------
                # VALIDA QUANTIDADE
                # ------------------------------------------

                if (
                    alvo > 0
                    and len(
                        slots_escolhidos
                    )
                    != alvo
                ):
                    total_inconsistencias_quantidade += 1

                    logging.error(
                        f"❌ QUANTIDADE MAGNÉTICA "
                        f"INCONSISTENTE: "
                        f"{professor}, "
                        f"'{atividade}', "
                        f"alvo={alvo}, "
                        f"escolhidos="
                        f"{len(slots_escolhidos)}."
                    )

                slots_ok = 0

                for slot_id in (
                    slots_escolhidos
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
                        TypeError,
                        ValueError,
                    ):
                        logging.error(
                            f"❌ Slot magnético "
                            f"inválido para "
                            f"'{atividade}' de "
                            f"{professor}: "
                            f"{slot_id}."
                        )

                        continue

                    conflito = (
                        self._buscar_conflito_professor(
                            grid=grid,
                            professor=professor,
                            dia=dia,
                            aula=aula,
                        )
                    )

                    if conflito:

                        total_conflitos_magneticos += 1

                        logging.error(
                            f"❌ INCONSISTÊNCIA "
                            f"DE ATIVIDADE MAGNÉTICA: "
                            f"{professor} em "
                            f"{dia}_{aula} já "
                            f"possui "
                            f"'{conflito.texto}' "
                            f"(bloco "
                            f"{conflito.bloco_id})."
                        )

                        continue

                    try:
                        grid.set(
                            turma=turma_virtual,
                            dia=dia,
                            aula=aula,
                            texto=atividade,
                            bloco_id="MAGNETICA",
                            professor=professor,
                        )

                        slots_ok += 1
                        total_slots_magneticos += 1

                    except Exception as e:

                        logging.error(
                            f"❌ Erro ao "
                            f"materializar atividade "
                            f"magnética "
                            f"'{atividade}' de "
                            f"{professor} em "
                            f"{dia}_{aula}: {e}"
                        )

                total_atividades_magneticas += 1

                logging.info(
                    f"🧲 {professor}: "
                    f"'{atividade}', "
                    f"{slots_ok}/"
                    f"{len(slots_escolhidos)} "
                    f"slot(s) materializados."
                )

            logging.info(
                f"✅ Atividades magnéticas "
                f"materializadas: "
                f"{total_atividades_magneticas}."
            )

            logging.info(
                f"🧲 Total de slots magnéticos "
                f"materializados: "
                f"{total_slots_magneticos}."
            )

            if (
                total_inconsistencias_quantidade
                > 0
            ):
                logging.error(
                    f"❌ Atividades magnéticas "
                    f"com quantidade inconsistente: "
                    f"{total_inconsistencias_quantidade}."
                )

            else:

                logging.info(
                    "✅ Todas as atividades magnéticas "
                    "mantiveram a quantidade "
                    "determinada pelo Solver."
                )

            if (
                total_conflitos_magneticos
                > 0
            ):
                logging.error(
                    f"❌ Conflitos encontrados "
                    f"na materialização das "
                    f"atividades magnéticas: "
                    f"{total_conflitos_magneticos}."
                )

            else:

                logging.info(
                    "✅ Nenhum conflito encontrado "
                    "na materialização das "
                    "atividades magnéticas."
                )

            logging.info(
                "=" * 50
                + "\n"
            )

        # ==================================================
        # 6. A DEFINIR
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
        #
        # A atividade magnética é materializada ANTES
        # de A DEFINIR.
        #
        # Assim, além da restrição existente no modelo,
        # o Grid também funciona como auditoria final:
        #
        # MAGNETICA e A DEFINIR nunca podem coexistir
        # para o mesmo professor no mesmo slot.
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

                    conflito = (
                        self._buscar_conflito_professor(
                            grid=grid,
                            professor=prof,
                            dia=dia,
                            aula=aula,
                        )
                    )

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
        # 7. INDISPONIBILIDADE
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

                if not prof_nome:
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

                    conflito = (
                        self._buscar_conflito_professor(
                            grid=grid,
                            professor=prof_nome,
                            dia=dia,
                            aula=aula,
                        )
                    )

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