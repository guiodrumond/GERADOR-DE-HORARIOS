import logging
from collections import defaultdict


class BlockContinuousHandler:
    """
    BLOCO_CONTINUO_MINIMO

    Exemplos:

        CHSA_BLOCO_CONTINUO_MINIMO = 4
            Regra ativa.
            Exige uma janela contínua mínima de 4 aulas.

        CHSA_BLOCO_CONTINUO_MINIMO = 0
            Regra desligada.
            Nenhuma janela ou constraint é criada.

    Integração com COLAR_DUPLAS:

    Se existir COLAR_DUPLAS = S para uma área e uma turma
    pertencer a professor dessa área com CH 25/26 e pelo menos
    duas turmas atribuídas, CHSA/CNST/LEST dessa turma serão
    tratados pela ColarDuplasHandler.

    Para turmas não gerenciadas por COLAR_DUPLAS,
    o comportamento original é mantido.

    IMPORTANTE:

    Valor <= 0 significa que BLOCO_CONTINUO_MINIMO está
    explicitamente DESLIGADO para aquele alvo.
    """

    VALORES_ATIVOS = {
        "S",
        "SIM",
        "TRUE",
        "1",
        "V",
        "VERDADEIRO",
    }

    INVALIDOS = {
        "",
        "NONE",
        "NAN",
        "A DEFINIR",
    }

    AREAS_FLEXIVEIS = {
        "CHSA",
        "CNST",
        "LEST",
    }

    CARGAS_ELEGIVEIS = {
        25,
        26,
    }

    def __init__(
        self,
        model,
        variables,
        base,
        regras_do_alvo,
    ):
        self.model = model
        self.variables = variables
        self.base = base
        self.regras_do_alvo = regras_do_alvo

        self.componente_para_area = (
            self._criar_mapa_componente_area()
        )

        self.aulas_por_dia = (
            self._mapear_aulas_por_dia()
        )

        self.turmas_gerenciadas_colagem = (
            self._mapear_turmas_gerenciadas_colagem()
        )

    # ==================================================
    # REGRA PRINCIPAL
    # ==================================================

    def apply(
        self,
        regra,
    ):

        alvo = self._norm(
            regra.alvo
        )

        try:
            minimo = int(
                float(
                    regra.valor
                )
            )

        except (
            TypeError,
            ValueError,
        ):

            raise ValueError(
                f"Valor inválido para "
                f"{alvo}_BLOCO_CONTINUO_MINIMO: "
                f"'{regra.valor}'. "
                f"Use 0 para desligar ou um inteiro "
                f"positivo para ativar a regra."
            )

        # ==================================================
        # INTERRUPTOR DA REGRA
        # ==================================================
        #
        # 0 = desligado.
        #
        # Retornamos ANTES de criar janelas ou BoolVars.
        # Isso também evita adicionar peso desnecessário
        # ao modelo CP-SAT.
        # ==================================================

        if minimo <= 0:

            logging.info(
                "BLOCO_CONTINUO_MINIMO %s "
                "desativado na planilha "
                "(valor=%s).",
                alvo,
                minimo,
            )

            return 0

        logging.info(
            "BLOCO_CONTINUO_MINIMO %s ativo "
            "com mínimo de %s aula(s).",
            alvo,
            minimo,
        )

        quantidade = 0

        for turma in self._turmas():

            turma_norm = self._norm(
                turma
            )

            # ------------------------------------------
            # COLAR_DUPLAS assume CHSA/CNST/LEST
            # dessas turmas quando ambas as regras
            # estão ativas.
            # ------------------------------------------

            if (
                alvo in self.AREAS_FLEXIVEIS
                and turma_norm
                in self.turmas_gerenciadas_colagem
            ):
                continue

            blocos = (
                self._blocos_do_alvo(
                    turma,
                    alvo,
                )
            )

            if not blocos:
                continue

            janelas = (
                self._criar_janelas(
                    turma,
                    alvo,
                    minimo,
                )
            )

            if not janelas:

                raise ValueError(
                    f"Impossível aplicar regra: "
                    f"não há janela possível para "
                    f"'{alvo}' na turma '{turma}' "
                    f"com tamanho mínimo de "
                    f"{minimo} aulas."
                )

            # Pelo menos uma janela precisa ser ativa.
            self.model.Add(
                sum(
                    janela_var
                    for (
                        janela_var,
                        _,
                        _,
                    )
                    in janelas
                )
                >= 1
            )

            quantidade += 1

            for (
                janela_var,
                dia,
                aula_inicio,
            ) in janelas:

                aula_final = (
                    aula_inicio
                    + minimo
                    - 1
                )

                termos = []

                for bloco in blocos:

                    termos.extend(
                        self._termos_area_na_janela(
                            bloco,
                            alvo,
                            dia,
                            aula_inicio,
                            aula_final,
                        )
                    )

                if not termos:

                    self.model.Add(
                        janela_var == 0
                    )

                    continue

                self.model.Add(
                    sum(termos)
                    >=
                    minimo
                ).OnlyEnforceIf(
                    janela_var
                )

        return quantidade

    # ==================================================
    # TURMAS GERENCIADAS POR COLAR_DUPLAS
    # ==================================================

    def _mapear_turmas_gerenciadas_colagem(
        self,
    ):

        alvos_colagem = (
            self._alvos_colar_duplas_ativos()
        )

        if not alvos_colagem:
            return set()

        professores_elegiveis = {}

        for professor in (
            self.base.professores
        ):

            nome = self._norm(
                professor.nome
            )

            if nome in self.INVALIDOS:
                continue

            try:
                ch = int(
                    float(
                        professor.carga_horaria
                    )
                )

            except (
                TypeError,
                ValueError,
            ):
                continue

            if (
                ch
                not in self.CARGAS_ELEGIVEIS
            ):
                continue

            especialidade = self._norm(
                getattr(
                    professor,
                    "especialidade",
                    None,
                )
            )

            componente = self._norm(
                getattr(
                    professor,
                    "componente",
                    None,
                )
            )

            area_especialidade = (
                self.componente_para_area.get(
                    especialidade
                )
            )

            alvo_professor = None

            for alvo in alvos_colagem:

                if (
                    componente == alvo
                    or especialidade == alvo
                    or area_especialidade == alvo
                ):

                    alvo_professor = alvo
                    break

            if alvo_professor is None:
                continue

            professores_elegiveis[
                nome
            ] = alvo_professor

        if not professores_elegiveis:
            return set()

        # Professor -> conjunto de turmas
        turmas_por_professor = (
            defaultdict(set)
        )

        for atribuicao in (
            self.base.atribuicoes
        ):

            professor = self._norm(
                atribuicao.professor
            )

            if (
                professor
                not in professores_elegiveis
            ):
                continue

            especialidade = self._norm(
                atribuicao.especialidade
            )

            alvo = (
                professores_elegiveis[
                    professor
                ]
            )

            if not (
                especialidade == alvo
                or self.componente_para_area.get(
                    especialidade
                ) == alvo
            ):
                continue

            turmas_por_professor[
                professor
            ].add(
                self._norm(
                    atribuicao.turma
                )
            )

        # Só é gerenciada se o professor possui
        # pelo menos duas turmas.
        resultado = set()

        for professor, turmas in (
            turmas_por_professor.items()
        ):

            if len(turmas) < 2:
                continue

            resultado.update(
                turmas
            )

        return resultado

    def _alvos_colar_duplas_ativos(
        self,
    ):

        resultado = set()

        for padrao in getattr(
            self.base,
            "padroes_pedagogicos",
            [],
        ):

            if (
                self._norm(
                    padrao.tipo
                )
                != "COLAR_DUPLAS"
            ):
                continue

            if (
                self._norm(
                    padrao.valor
                )
                not in self.VALORES_ATIVOS
            ):
                continue

            resultado.add(
                self._norm(
                    padrao.componente
                )
            )

        return resultado

    # ==================================================
    # BLOCOS E MAPEAMENTOS
    # ==================================================

    def _blocos_do_alvo(
        self,
        turma,
        alvo,
    ):

        blocos = []

        for bloco in (
            self.base.blocos
        ):

            if (
                self._norm(
                    bloco.turma
                )
                ==
                self._norm(
                    turma
                )
                and self._bloco_pertence_ao_alvo(
                    bloco,
                    alvo,
                )
            ):

                blocos.append(
                    bloco
                )

        return blocos

    def _bloco_pertence_ao_alvo(
        self,
        bloco,
        alvo,
    ):

        alvo = self._norm(
            alvo
        )

        componentes = (
            bloco.componentes
            if isinstance(
                bloco.componentes,
                (list, tuple, set),
            )
            else [bloco.componentes]
        )

        for componente in (
            componentes
        ):

            componente = self._norm(
                componente
            )

            if componente == alvo:
                return True

            if (
                self.componente_para_area.get(
                    componente
                )
                == alvo
            ):
                return True

        return False

    def _criar_mapa_componente_area(
        self,
    ):

        return {
            self._norm(
                esp.sigla
            ):
            self._norm(
                esp.componente
            )

            for esp
            in self.base.especialidades
        }

    def _mapear_aulas_por_dia(
        self,
    ):

        mapa = defaultdict(list)

        for slot in (
            self.base.slots
        ):

            mapa[
                self._norm(
                    slot.dia
                )
            ].append(
                int(
                    slot.aula
                )
            )

        for dia in mapa:
            mapa[dia].sort()

        return dict(mapa)

    def _turmas(
        self,
    ):

        return sorted(
            [
                turma.codigo
                for turma
                in self.base.turmas
                if turma.ativa
            ]
        )

    # ==================================================
    # JANELAS
    # ==================================================

    def _criar_janelas(
        self,
        turma,
        alvo,
        tamanho_minimo,
    ):

        janelas = []

        for (
            dia,
            aulas,
        ) in self.aulas_por_dia.items():

            for aula_inicio in aulas:

                aula_final = (
                    aula_inicio
                    + tamanho_minimo
                    - 1
                )

                if aula_final not in aulas:
                    continue

                nome = (
                    f"janela_"
                    f"{turma}_"
                    f"{alvo}_"
                    f"{dia}_"
                    f"{aula_inicio}_"
                    f"{aula_final}"
                )

                var = (
                    self.model.NewBoolVar(
                        self._nome_seguro(
                            nome
                        )
                    )
                )

                janelas.append(
                    (
                        var,
                        dia,
                        aula_inicio,
                    )
                )

        return janelas

    def _termos_area_na_janela(
        self,
        bloco,
        alvo,
        dia,
        aula_inicio,
        aula_final,
    ):

        termos = []

        for (
            slot_id,
            var,
        ) in self.variables[
            bloco.id
        ].items():

            slot_dia, slot_aula = (
                slot_id.split("_")
            )

            slot_dia = self._norm(
                slot_dia
            )

            slot_aula = int(
                slot_aula
            )

            if slot_dia != dia:
                continue

            coeficiente = (
                self._coeficiente_area_na_janela(
                    bloco,
                    alvo,
                    slot_aula,
                    aula_inicio,
                    aula_final,
                )
            )

            if coeficiente > 0:

                termos.append(
                    coeficiente
                    * var
                )

        return termos

    def _coeficiente_area_na_janela(
        self,
        bloco,
        alvo,
        bloco_inicio,
        janela_inicio,
        janela_final,
    ):

        if not self._bloco_pertence_ao_alvo(
            bloco,
            alvo,
        ):
            return 0

        bloco_final = (
            bloco_inicio
            + int(
                float(
                    bloco.tamanho
                )
            )
            - 1
        )

        inicio_intersecao = max(
            bloco_inicio,
            janela_inicio,
        )

        fim_intersecao = min(
            bloco_final,
            janela_final,
        )

        if (
            inicio_intersecao
            >
            fim_intersecao
        ):
            return 0

        return (
            fim_intersecao
            - inicio_intersecao
            + 1
        )

    # ==================================================
    # UTIL
    # ==================================================

    def _norm(
        self,
        valor,
    ):

        if valor is None:
            return ""

        return str(
            valor
        ).strip().upper()

    def _nome_seguro(
        self,
        texto,
    ):

        return (
            str(texto)
            .replace(" ", "_")
            .replace("+", "_")
            .replace("-", "_")
            .replace("/", "_")
        )