import logging
from collections import defaultdict


class MaxDiasConstraint:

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
        plan_ind_vars=None,
        a_definir_vars=None,
        atividade_ocupacao_vars=None,
        magnetica_ocupacao_vars=None,
        flexivel=False,
    ):
        self.model = model
        self.variables = variables
        self.base = base

        self.reuniao_vars = (
            reuniao_vars
            or {}
        )

        self.plan_ind_vars = (
            plan_ind_vars
            or {}
        )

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
        #
        # Cada BoolVar representa uma ocupação real.
        # ==================================================

        self.a_definir_vars = (
            a_definir_vars
            or {}
        )

        # ==================================================
        # ATIVIDADES AVULSAS LIVRES
        # ==================================================
        #
        # Estrutura produzida por
        # AtividadesAvulsasConstraint:
        #
        # {
        #     "ADONIAS": {
        #         "SEG_1": [BoolVar, ...],
        #         "SEG_2": [BoolVar, ...],
        #         ...
        #     }
        # }
        #
        # A BoolVar representa uma janela de atividade
        # livre que, se selecionada, ocupa aquele slot.
        # ==================================================

        self.atividade_ocupacao_vars = (
            atividade_ocupacao_vars
            or {}
        )

        # ==================================================
        # ATIVIDADES MAGNÉTICAS
        # ==================================================
        #
        # Estrutura produzida por
        # AtividadesMagneticasConstraint:
        #
        # {
        #     "NATHALIA LUIZA": {
        #         "SEG_1": [BoolVar, ...],
        #         "SEG_2": [BoolVar, ...],
        #         ...
        #     }
        # }
        #
        # Diferentemente da atividade avulsa livre,
        # cada BoolVar magnética representa diretamente
        # a ocupação real daquele slot.
        #
        # Se qualquer BoolVar magnética de um dia for 1,
        # aquele dia conta como trabalhado.
        # ==================================================

        self.magnetica_ocupacao_vars = (
            magnetica_ocupacao_vars
            or {}
        )

        self.flexivel = flexivel

        # ==================================================
        # RELATÓRIO DO MODO FLEXÍVEL
        # ==================================================

        self.excessos = {}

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
            else str(
                valor
            ).strip().upper()
        )

    def _clean_slot(
        self,
        slot_str,
    ):
        try:
            if "_" in str(
                slot_str
            ):
                d, a = str(
                    slot_str
                ).split("_")

                return (
                    f"{d.strip().upper()}_"
                    f"{int(float(a))}"
                )

        except Exception:
            pass

        return (
            str(
                slot_str
            )
            .strip()
            .upper()
        )

    def _dias(
        self,
    ):
        dias = []

        for slot in (
            self.base.slots
        ):
            dia = self._norm(
                slot.dia
            )

            if dia not in dias:
                dias.append(
                    dia
                )

        return dias

    # ==================================================
    # PA / PV E ATIVIDADES AVULSAS FIXAS
    # DIAS FIXOS
    # ==================================================

    def _mapear_fantasmas(
        self,
    ):
        """
        Retorna dias obrigatórios por professor.

        Inclui:

        - PA;
        - PV;
        - atividades avulsas FIXAS.

        Não inclui:

        - atividades avulsas LIVRES;
        - atividades MAGNÉTICAS;
        - A DEFINIR;
        - planejamento coletivo.

        Essas ocupações possuem dia decidido
        pelo Solver.
        """

        fantasmas = {
            self._norm(
                p.nome
            ): set()
            for p
            in self.base.professores
            if p.nome
        }

        # ==================================================
        # ATIVIDADES AVULSAS FIXAS
        # ==================================================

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

            if (
                p_nome
                not in fantasmas
            ):
                continue

            # Atividade livre não tem dia fixo.
            if not getattr(
                ativ,
                "fixa",
                False,
            ):
                continue

            dia = self._norm(
                ativ.dia
            )

            if not dia:
                continue

            fantasmas[
                p_nome
            ].add(
                dia
            )

        # ==================================================
        # PA / PV
        # ==================================================
        #
        # Chave:
        #
        # (ano, tipo)
        #
        # Assim PA e PV do mesmo ano
        # não se sobrescrevem.
        # ==================================================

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

            ano = (
                partes[1][:-2]
                if partes[1].endswith(
                    ".0"
                )
                else partes[1]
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

        dias_por_ano = defaultdict(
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

            if dia:
                dias_por_ano[
                    ano
                ].add(
                    dia
                )

        for prof in (
            self.base.professores
        ):
            p_nome = self._norm(
                prof.nome
            )

            if (
                p_nome
                not in fantasmas
                or not prof.anos_atuacao
            ):
                continue

            for ano in str(
                prof.anos_atuacao
            ).split(","):

                ano = ano.strip()

                ano = (
                    ano[:-2]
                    if ano.endswith(
                        ".0"
                    )
                    else ano
                )

                fantasmas[
                    p_nome
                ] |= (
                    dias_por_ano.get(
                        ano,
                        set(),
                    )
                )

        return fantasmas

    # ==================================================
    # MAPAS DE PROFESSORES
    # ==================================================

    def _mapa_professores(
        self,
    ):
        mapa = defaultdict(
            set
        )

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
            profs.add(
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

            for comp in (
                componentes
            ):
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
    # REUNIÕES POR PROFESSOR
    # ==================================================

    def _reunioes_por_prof(
        self,
    ):
        resultado = defaultdict(
            list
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
                p.nome: p
                for p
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

                convocados = {
                    self._norm(
                        p
                    )
                    for p
                    in matcher.filtrar_professores(
                        plan
                    )
                    if self._norm(
                        p
                    )
                    not in self.INVALIDOS
                }

                for p_nome in (
                    convocados
                ):
                    for (
                        raw_slot,
                        var_plan,
                    ) in slots_dict.items():

                        resultado[
                            p_nome
                        ].append(
                            (
                                self._clean_slot(
                                    raw_slot
                                ),
                                var_plan,
                            )
                        )

        except Exception as e:

            logging.error(
                "Erro ao mapear "
                "planejamento coletivo "
                f"no Max Dias: {e}"
            )

        return resultado

    # ==================================================
    # ATIVIDADES AVULSAS LIVRES POR PROFESSOR
    # ==================================================

    def _avulsas_livres_por_prof(
        self,
    ):
        """
        Converte atividade_ocupacao_vars em:

        {
            PROFESSOR: [
                ("SEG_1", BoolVar),
                ("SEG_2", BoolVar),
                ...
            ]
        }

        A mesma BoolVar pode aparecer em mais
        de um slot quando a atividade possui
        duração > 1.

        Isso é correto para Max Dias porque
        posteriormente todas as ocupações do
        mesmo dia alimentam uma única variável
        dia_ativo.
        """

        resultado = defaultdict(
            list
        )

        for (
            professor,
            slots_dict,
        ) in (
            self
            .atividade_ocupacao_vars
            .items()
        ):
            p_nome = self._norm(
                professor
            )

            if p_nome in self.INVALIDOS:
                continue

            for (
                raw_slot,
                vars_ocupacao,
            ) in slots_dict.items():

                slot_id = (
                    self._clean_slot(
                        raw_slot
                    )
                )

                for var in (
                    vars_ocupacao
                    or []
                ):
                    resultado[
                        p_nome
                    ].append(
                        (
                            slot_id,
                            var,
                        )
                    )

        return resultado

    # ==================================================
    # ATIVIDADES MAGNÉTICAS POR PROFESSOR
    # ==================================================

    def _magneticas_por_prof(
        self,
    ):
        """
        Converte magnetica_ocupacao_vars em:

        {
            PROFESSOR: [
                ("SEG_1", BoolVar),
                ("SEG_2", BoolVar),
                ...
            ]
        }

        Cada BoolVar representa diretamente a
        ocupação magnética daquele slot.

        Exemplo:

        ARTIC PLAN 2 ANO
        QUI_3 = 1

        significa que o professor trabalha na
        quinta-feira e, portanto, QUI deve ser
        considerada no Max Dias.
        """

        resultado = defaultdict(
            list
        )

        for (
            professor,
            slots_dict,
        ) in (
            self
            .magnetica_ocupacao_vars
            .items()
        ):
            p_nome = self._norm(
                professor
            )

            if p_nome in self.INVALIDOS:
                continue

            for (
                raw_slot,
                vars_ocupacao,
            ) in slots_dict.items():

                slot_id = (
                    self._clean_slot(
                        raw_slot
                    )
                )

                for var in (
                    vars_ocupacao
                    or []
                ):
                    resultado[
                        p_nome
                    ].append(
                        (
                            slot_id,
                            var,
                        )
                    )

        return resultado

    # ==================================================
    # BUILD
    # ==================================================

    def build(
        self,
    ):
        modo = (
            "FLEXÍVEL (penalidade)"
            if self.flexivel
            else "RÍGIDO"
        )

        logging.info(
            "⚖️ Construindo restrição de "
            f"Max Dias | Modo: {modo}"
        )

        dias = self._dias()

        fantasmas = (
            self._mapear_fantasmas()
        )

        mapa = (
            self._mapa_professores()
        )

        reunioes = (
            self._reunioes_por_prof()
        )

        avulsas_livres = (
            self._avulsas_livres_por_prof()
        )

        magneticas = (
            self._magneticas_por_prof()
        )

        # ==================================================
        # BLOCOS POR PROFESSOR
        # ==================================================

        blocos_por_prof = defaultdict(
            list
        )

        for bloco in (
            self.base.blocos
        ):
            for prof in (
                self._profs_do_bloco(
                    bloco,
                    mapa,
                )
            ):
                blocos_por_prof[
                    prof
                ].append(
                    bloco
                )

        aplicados = 0

        professores_com_avulsa_livre = 0

        professores_com_magnetica = 0

        # ==================================================
        # PROFESSORES
        # ==================================================

        for prof in (
            self.base.professores
        ):
            if not prof.nome:
                continue

            p_nome = self._norm(
                prof.nome
            )

            try:
                max_dias = int(
                    float(
                        prof.max_dias
                    )
                )

            except (
                TypeError,
                ValueError,
            ):
                continue

            # ------------------------------------------
            # SEM RESTRIÇÃO ÚTIL
            # ------------------------------------------
            #
            # Exemplo:
            #
            # semana com 5 dias
            # Max Dias = 5
            #
            # qualquer distribuição semanal já
            # satisfaz automaticamente a regra.
            # ------------------------------------------

            if max_dias >= len(
                dias
            ):
                continue

            atividades_por_dia = (
                defaultdict(
                    list
                )
            )

            # ==========================================
            # 1. AULAS
            # ==========================================

            for bloco in (
                blocos_por_prof.get(
                    p_nome,
                    [],
                )
            ):
                for (
                    slot_id,
                    var_bloco,
                ) in self.variables.get(
                    bloco.id,
                    {},
                ).items():

                    dia = (
                        self._clean_slot(
                            slot_id
                        )
                        .split("_")[0]
                    )

                    atividades_por_dia[
                        dia
                    ].append(
                        var_bloco
                    )

            # ==========================================
            # 2. REUNIÕES COLETIVAS
            # ==========================================

            for (
                slot_id,
                var_plan,
            ) in reunioes.get(
                p_nome,
                [],
            ):
                dia = (
                    slot_id.split(
                        "_"
                    )[0]
                )

                atividades_por_dia[
                    dia
                ].append(
                    var_plan
                )

            # ==========================================
            # 3. PLANEJAMENTO INDIVIDUAL
            # ==========================================

            plan_ind = (
                self.plan_ind_vars.get(
                    p_nome
                )
                or self.plan_ind_vars.get(
                    str(
                        prof.nome
                    ).strip()
                )
                or {}
            )

            for (
                slot_id,
                var_pi,
            ) in plan_ind.items():

                dia = (
                    self._clean_slot(
                        slot_id
                    )
                    .split("_")[0]
                )

                atividades_por_dia[
                    dia
                ].append(
                    var_pi
                )

            # ==========================================
            # 4. A DEFINIR
            # ==========================================
            #
            # A DEFINIR é ocupação real da jornada.
            # ==========================================

            a_definir = (
                self.a_definir_vars.get(
                    p_nome
                )
                or self.a_definir_vars.get(
                    str(
                        prof.nome
                    ).strip()
                )
                or {}
            )

            for (
                slot_id,
                var_adef,
            ) in a_definir.items():

                dia = (
                    self._clean_slot(
                        slot_id
                    )
                    .split("_")[0]
                )

                atividades_por_dia[
                    dia
                ].append(
                    var_adef
                )

            # ==========================================
            # 5. ATIVIDADES AVULSAS LIVRES
            # ==========================================
            #
            # Uma atividade livre conta no dia
            # escolhido pelo Solver.
            #
            # Exemplo:
            #
            # ORIENTAÇÃO = 2 aulas
            #
            # janela QUA_3
            #
            # ocupa:
            #
            # QUA_3
            # QUA_4
            #
            # Ambas pertencem à QUA.
            #
            # O dia continua contando apenas uma vez.
            # ==========================================

            avulsas_professor = (
                avulsas_livres.get(
                    p_nome,
                    [],
                )
            )

            if avulsas_professor:
                professores_com_avulsa_livre += 1

            for (
                slot_id,
                var_avulsa,
            ) in avulsas_professor:

                dia = (
                    self._clean_slot(
                        slot_id
                    )
                    .split("_")[0]
                )

                atividades_por_dia[
                    dia
                ].append(
                    var_avulsa
                )

            # ==========================================
            # 6. ATIVIDADES MAGNÉTICAS
            # ==========================================
            #
            # Cada período magnético é uma ocupação
            # real do professor.
            #
            # Exemplo:
            #
            # SEG_2 = 1
            # SEG_5 = 1
            # SEG_6 = 1
            #
            # continua significando apenas:
            #
            # SEG = dia trabalhado.
            #
            # O Max Dias conta dias distintos,
            # não quantidade de períodos.
            # ==========================================

            magneticas_professor = (
                magneticas.get(
                    p_nome,
                    [],
                )
            )

            if magneticas_professor:
                professores_com_magnetica += 1

            for (
                slot_id,
                var_magnetica,
            ) in magneticas_professor:

                dia = (
                    self._clean_slot(
                        slot_id
                    )
                    .split("_")[0]
                )

                atividades_por_dia[
                    dia
                ].append(
                    var_magnetica
                )

            # ==========================================
            # LIMPEZA DE VARIÁVEIS REPETIDAS
            # ==========================================
            #
            # Algumas fontes podem inserir a mesma
            # BoolVar mais de uma vez no mesmo dia.
            #
            # AddMaxEquality não precisa receber
            # referências duplicadas.
            # ==========================================

            for dia in list(
                atividades_por_dia.keys()
            ):
                atividades_por_dia[
                    dia
                ] = list(
                    dict.fromkeys(
                        atividades_por_dia[
                            dia
                        ]
                    )
                )

            # ==========================================
            # 7. DIAS TRABALHADOS
            # ==========================================

            dias_trabalhados = []

            dias_vars = {}

            dias_fixos = []

            for dia in (
                dias
            ):
                # --------------------------------------
                # PA/PV E AVULSAS FIXAS
                # --------------------------------------
                #
                # Estes dias estão obrigatoriamente
                # ativos, independentemente das
                # decisões do Solver.
                # --------------------------------------

                if (
                    dia
                    in fantasmas.get(
                        p_nome,
                        set(),
                    )
                ):
                    dias_trabalhados.append(
                        1
                    )

                    dias_fixos.append(
                        dia
                    )

                    continue

                # --------------------------------------
                # OCUPAÇÕES VARIÁVEIS
                # --------------------------------------

                ativ = list(
                    dict.fromkeys(
                        atividades_por_dia.get(
                            dia,
                            [],
                        )
                    )
                )

                if ativ:
                    dia_ativo = (
                        self.model.NewBoolVar(
                            f"dia_ativo_"
                            f"{p_nome}_"
                            f"{dia}"
                        )
                    )

                    self.model.AddMaxEquality(
                        dia_ativo,
                        ativ,
                    )

                    dias_trabalhados.append(
                        dia_ativo
                    )

                    dias_vars[
                        dia
                    ] = dia_ativo

            if not dias_trabalhados:
                continue

            # ==========================================
            # 8. FLEXÍVEL OU RÍGIDO
            # ==========================================

            if self.flexivel:

                excesso = (
                    self.model.NewIntVar(
                        0,
                        len(
                            dias
                        ),
                        f"excesso_dias_"
                        f"{p_nome}",
                    )
                )

                self.model.Add(
                    sum(
                        dias_trabalhados
                    )
                    - max_dias
                    <= excesso
                )

                self.excessos[
                    p_nome
                ] = {
                    "var": excesso,
                    "max_dias": max_dias,
                    "dias_vars": dias_vars,
                    "dias_fixos": dias_fixos,
                }

            else:

                self.model.Add(
                    sum(
                        dias_trabalhados
                    )
                    <= max_dias
                )

            aplicados += 1

            logging.debug(
                f" 👤 {p_nome} | "
                f"Max Dias: {max_dias} | "
                f"Dias fixos "
                f"(PA/PV/avulsas fixas): "
                f"{dias_fixos}"
            )

        # ==================================================
        # RESUMO
        # ==================================================

        logging.info(
            " Professores com limite "
            f"de dias aplicado: "
            f"{aplicados}"
        )

        logging.info(
            "🧩 Professores com "
            "atividade avulsa livre "
            "considerada no Max Dias: "
            f"{professores_com_avulsa_livre}"
        )

        logging.info(
            "🧲 Professores com "
            "atividade magnética "
            "considerada no Max Dias: "
            f"{professores_com_magnetica}"
        )

        return aplicados

    # ==================================================
    # RELATÓRIO
    # MODO FLEXÍVEL
    # ==================================================

    def log_excessos(
        self,
        solver,
    ):
        logging.info(
            "=" * 60
        )

        logging.info(
            "⚖️ EXCESSO DE DIAS "
            "(Max Dias flexível)"
        )

        logging.info(
            "=" * 60
        )

        total = 0

        for (
            p_nome,
            info,
        ) in sorted(
            self.excessos.items()
        ):
            valor = solver.Value(
                info[
                    "var"
                ]
            )

            if valor <= 0:
                continue

            total += 1

            usados = sorted(
                set(
                    info[
                        "dias_fixos"
                    ]
                )
                |
                {
                    dia
                    for (
                        dia,
                        var,
                    )
                    in info[
                        "dias_vars"
                    ].items()
                    if solver.Value(
                        var
                    )
                }
            )

            logging.warning(
                f" ⚠️ {p_nome} | "
                f"Max Dias: "
                f"{info['max_dias']} | "
                f"Usados: "
                f"{len(usados)} "
                f"{usados} | "
                f"Excesso: {valor} | "
                f"Fixos "
                f"(PA/PV/avulsas fixas): "
                f"{info['dias_fixos']}"
            )

        if total:

            logging.warning(
                " Professores acima "
                f"do limite: {total} "
                f"de "
                f"{len(self.excessos)}"
            )

        else:

            logging.info(
                " ✅ Todos os professores "
                "dentro do Max Dias."
            )

        logging.info(
            "=" * 60
        )

        return total