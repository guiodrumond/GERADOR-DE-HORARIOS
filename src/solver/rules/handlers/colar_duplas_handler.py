import logging
from collections import defaultdict
from itertools import combinations


class ColarDuplasHandler:
    """
    Regra pedagógica: COLAR_DUPLAS

    Exemplo:
        MEST | COLAR_DUPLAS | S

    Regra:

    1. Atua somente quando COLAR_DUPLAS estiver ativo.
    2. Identifica professores do alvo com CH 25 ou 26.
    3. O professor precisa possuir pelo menos duas turmas elegíveis.
    4. Para cada professor elegível, o Solver escolhe exatamente UMA
       colagem entre duas turmas diferentes.
    5. Cada colagem une dois blocos de tamanho 2, formando quatro
       aulas consecutivas para o professor.
    6. A escolha pode usar qualquer combinação A/B dos blocos.

    Integração opcional com BLOCO_CONTINUO_MINIMO:

    7. Se CHSA, CNST e LEST possuírem BLOCO_CONTINUO_MINIMO > 0:
       - nas turmas que participarem da colagem:
         CHSA + CNST + LEST >= 2 padrões contínuos satisfeitos;
       - nas demais turmas gerenciadas:
         CHSA + CNST + LEST >= 3.

    8. Se CHSA, CNST e LEST estiverem com
       BLOCO_CONTINUO_MINIMO <= 0:
       - nenhuma variável de satisfação contínua é criada;
       - nenhuma janela contínua é criada por este handler;
       - COLAR_DUPLAS funciona independentemente das áreas.

    9. FTP BLOCO4 não é flexibilizado.

    A variável de candidato representa uma ESCOLHA pedagógica.
    Se candidato = 1, os dois blocos são obrigados às posições
    correspondentes.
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

    AREAS_CONTINUAS = (
        "CHSA",
        "CNST",
        "LEST",
    )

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

        self.mapa_professores = (
            self._criar_mapa_professores()
        )

        self.aulas_por_dia = (
            self._mapear_aulas_por_dia()
        )

        # Diagnóstico / integração
        self.candidatos_por_professor = {}
        self.participa_por_turma = {}
        self.satisfacao_continua = {}

    # ==================================================
    # REGRA PRINCIPAL
    # ==================================================

    def apply(
        self,
        regra,
    ):

        if not self._ativo(
            regra.valor
        ):
            return 0

        alvo = self._norm(
            regra.alvo
        )

        logging.info(
            "COLAR_DUPLAS: construindo regra para %s "
            "(CH 25/26).",
            alvo,
        )

        estrutura = (
            self._blocos_por_professor_e_turma(
                alvo
            )
        )

        # Mantém somente professores que realmente
        # possuem duas ou mais turmas elegíveis.
        estrutura = {
            professor: turmas_blocos
            for professor, turmas_blocos
            in estrutura.items()
            if len(turmas_blocos) >= 2
        }

        if not estrutura:

            logging.info(
                "COLAR_DUPLAS %s: nenhum professor "
                "elegível encontrado.",
                alvo,
            )

            return 0

        professores_aplicados = 0

        # Todos os candidatos que envolvem determinada turma.
        candidatos_por_turma = defaultdict(list)

        # ==================================================
        # 1. CANDIDATOS DE COLAGEM
        # ==================================================

        for professor, turmas_blocos in sorted(
            estrutura.items()
        ):

            candidatos = (
                self._criar_candidatos_professor(
                    professor=professor,
                    turmas_blocos=turmas_blocos,
                    alvo=alvo,
                )
            )

            if not candidatos:

                raise ValueError(
                    f"COLAR_DUPLAS = S para {alvo}, "
                    f"mas o professor {professor} "
                    f"não possui nenhuma colagem possível."
                )

            vars_candidatos = [
                item["var"]
                for item in candidatos
            ]

            # Cada professor elegível terá exatamente
            # UMA ocorrência escolhida de COLAR_DUPLAS.
            self.model.AddExactlyOne(
                vars_candidatos
            )

            self.candidatos_por_professor[
                professor
            ] = candidatos

            for item in candidatos:

                candidatos_por_turma[
                    item["turma_a"]
                ].append(
                    item["var"]
                )

                candidatos_por_turma[
                    item["turma_b"]
                ].append(
                    item["var"]
                )

            professores_aplicados += 1

            logging.info(
                "COLAR_DUPLAS: %s | "
                "%s turmas | %s candidatos.",
                professor,
                len(turmas_blocos),
                len(candidatos),
            )

        # ==================================================
        # 2. VERIFICA SE EXISTE CONTINUIDADE ATIVA
        # ==================================================
        #
        # BLOCO_CONTINUO_MINIMO <= 0 significa DESLIGADO.
        #
        # Se todas estiverem desligadas, COLAR_DUPLAS termina
        # aqui. Não criamos nenhuma BoolVar de participação,
        # satisfação ou janela contínua.
        # ==================================================

        minimos_continuos = {}

        for area in self.AREAS_CONTINUAS:

            minimo = (
                self._valor_bloco_continuo_minimo(
                    area
                )
            )

            if (
                minimo is not None
                and minimo > 0
            ):
                minimos_continuos[
                    area
                ] = minimo

        if not minimos_continuos:

            logging.info(
                "COLAR_DUPLAS %s: aplicado a %s "
                "professor(es). "
                "BLOCO_CONTINUO_MINIMO de "
                "CHSA/CNST/LEST está desativado; "
                "nenhuma integração com áreas foi criada.",
                alvo,
                professores_aplicados,
            )

            return professores_aplicados

        # ==================================================
        # 3. CONFIGURAÇÃO PARCIAL DE CONTINUIDADE
        # ==================================================
        #
        # A regra 3 -> 2 pressupõe exatamente:
        #
        # CHSA
        # CNST
        # LEST
        #
        # Se somente uma ou duas estiverem ativas,
        # não aplicamos a flexibilização conjunta.
        #
        # O próprio BlockContinuousHandler tratará
        # normalmente as regras que estiverem ativas.
        # ==================================================

        areas_ativas = set(
            minimos_continuos.keys()
        )

        areas_esperadas = set(
            self.AREAS_CONTINUAS
        )

        if areas_ativas != areas_esperadas:

            logging.info(
                "COLAR_DUPLAS %s: aplicado a %s "
                "professor(es). "
                "Integração 2-de-3 com áreas não aplicada, "
                "pois apenas estas áreas possuem "
                "BLOCO_CONTINUO_MINIMO ativo: %s.",
                alvo,
                professores_aplicados,
                ", ".join(
                    sorted(
                        areas_ativas
                    )
                ),
            )

            return professores_aplicados

        # ==================================================
        # 4. TURMAS GERENCIADAS
        # ==================================================
        #
        # Chegamos aqui somente se:
        #
        # CHSA_BLOCO_CONTINUO_MINIMO > 0
        # CNST_BLOCO_CONTINUO_MINIMO > 0
        # LEST_BLOCO_CONTINUO_MINIMO > 0
        #
        # Nas turmas escolhidas:
        #     2 de 3 blocos contínuos.
        #
        # Nas não escolhidas:
        #     3 de 3.
        # ==================================================

        turmas_gerenciadas = set()

        for turmas_blocos in (
            estrutura.values()
        ):

            turmas_gerenciadas.update(
                turmas_blocos.keys()
            )

        # ==================================================
        # 5. VARIÁVEL PARTICIPA[turma]
        # ==================================================

        for turma in sorted(
            turmas_gerenciadas
        ):

            participa = (
                self.model.NewBoolVar(
                    self._nome_seguro(
                        f"participa_colagem_{alvo}_{turma}"
                    )
                )
            )

            candidatos_turma = (
                candidatos_por_turma.get(
                    turma,
                    []
                )
            )

            if candidatos_turma:

                # participa = OR(candidatos da turma)
                self.model.AddMaxEquality(
                    participa,
                    candidatos_turma,
                )

            else:

                self.model.Add(
                    participa == 0
                )

            self.participa_por_turma[
                turma
            ] = participa

        # ==================================================
        # 6. SATISFAÇÃO DOS BLOCOS CONTÍNUOS
        # ==================================================

        for turma in sorted(
            turmas_gerenciadas
        ):

            satisfacoes = {}

            for area in (
                self.AREAS_CONTINUAS
            ):

                minimo = (
                    minimos_continuos[
                        area
                    ]
                )

                satisfeito = (
                    self._criar_satisfacao_continua(
                        turma=turma,
                        alvo=area,
                        minimo=minimo,
                    )
                )

                satisfacoes[
                    area
                ] = satisfeito

            self.satisfacao_continua[
                turma
            ] = satisfacoes

            h = satisfacoes["CHSA"]
            c = satisfacoes["CNST"]
            l = satisfacoes["LEST"]

            participa = (
                self.participa_por_turma[
                    turma
                ]
            )

            # Regra central:
            #
            # não participante:
            #     H + C + L >= 3
            #
            # participante:
            #     H + C + L >= 2

            self.model.Add(
                h + c + l
                >=
                3 - participa
            )

        logging.info(
            "COLAR_DUPLAS %s: aplicado a %s "
            "professor(es), com %s turma(s) "
            "sob regra de continuidade condicional.",
            alvo,
            professores_aplicados,
            len(turmas_gerenciadas),
        )

        return professores_aplicados

    # ==================================================
    # CANDIDATOS DO PROFESSOR
    # ==================================================

    def _criar_candidatos_professor(
        self,
        professor,
        turmas_blocos,
        alvo,
    ):

        candidatos = []

        turmas = sorted(
            turmas_blocos.keys()
        )

        for turma_a, turma_b in combinations(
            turmas,
            2,
        ):

            blocos_a = (
                turmas_blocos[
                    turma_a
                ]
            )

            blocos_b = (
                turmas_blocos[
                    turma_b
                ]
            )

            for bloco_a in blocos_a:

                for bloco_b in blocos_b:

                    # ----------------------------------
                    # ORDEM A -> B
                    # ----------------------------------

                    candidatos.extend(
                        self._criar_candidatos_ordem(
                            professor=professor,
                            alvo=alvo,
                            turma_a=turma_a,
                            turma_b=turma_b,
                            bloco_primeiro=bloco_a,
                            bloco_segundo=bloco_b,
                        )
                    )

                    # ----------------------------------
                    # ORDEM B -> A
                    # ----------------------------------

                    candidatos.extend(
                        self._criar_candidatos_ordem(
                            professor=professor,
                            alvo=alvo,
                            turma_a=turma_b,
                            turma_b=turma_a,
                            bloco_primeiro=bloco_b,
                            bloco_segundo=bloco_a,
                        )
                    )

        return candidatos

    def _criar_candidatos_ordem(
        self,
        professor,
        alvo,
        turma_a,
        turma_b,
        bloco_primeiro,
        bloco_segundo,
    ):

        candidatos = []

        vars_primeiro = (
            self.variables.get(
                bloco_primeiro.id,
                {}
            )
        )

        vars_segundo = (
            self.variables.get(
                bloco_segundo.id,
                {}
            )
        )

        for (
            slot_primeiro,
            x_primeiro,
        ) in vars_primeiro.items():

            dia, aula = (
                self._parse_slot(
                    slot_primeiro
                )
            )

            slot_segundo = (
                f"{dia}_{aula + 2}"
            )

            x_segundo = (
                vars_segundo.get(
                    slot_segundo
                )
            )

            if x_segundo is None:
                continue

            nome = self._nome_seguro(
                "colar_"
                f"{alvo}_"
                f"{professor}_"
                f"{bloco_primeiro.id}_"
                f"{bloco_segundo.id}_"
                f"{dia}_{aula}"
            )

            escolha = (
                self.model.NewBoolVar(
                    nome
                )
            )

            # A variável "escolha" representa
            # a decisão pedagógica.
            #
            # Se for escolhida, os dois blocos
            # são fixados nas posições consecutivas.

            self.model.Add(
                x_primeiro == 1
            ).OnlyEnforceIf(
                escolha
            )

            self.model.Add(
                x_segundo == 1
            ).OnlyEnforceIf(
                escolha
            )

            candidatos.append(
                {
                    "var": escolha,
                    "professor": professor,
                    "turma_a": turma_a,
                    "turma_b": turma_b,
                    "bloco_a": bloco_primeiro.id,
                    "bloco_b": bloco_segundo.id,
                    "dia": dia,
                    "aula_inicio": aula,
                }
            )

        return candidatos

    # ==================================================
    # ESTRUTURA
    # PROFESSOR -> TURMA -> BLOCOS DE 2
    # ==================================================

    def _blocos_por_professor_e_turma(
        self,
        alvo,
    ):

        elegiveis = (
            self._professores_elegiveis(
                alvo
            )
        )

        resultado = defaultdict(
            lambda: defaultdict(list)
        )

        for bloco in self.base.blocos:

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

            if tamanho != 2:
                continue

            componentes = (
                bloco.componentes
                if isinstance(
                    bloco.componentes,
                    (list, tuple, set),
                )
                else [bloco.componentes]
            )

            for componente in componentes:

                if not self._componente_pertence_ao_alvo(
                    componente,
                    alvo,
                ):
                    continue

                turma = self._norm(
                    bloco.turma
                )

                chave = (
                    turma,
                    self._norm(
                        componente
                    ),
                )

                professores = (
                    self.mapa_professores.get(
                        chave,
                        set(),
                    )
                )

                for professor in professores:

                    if (
                        professor
                        not in elegiveis
                    ):
                        continue

                    lista = (
                        resultado[
                            professor
                        ][
                            turma
                        ]
                    )

                    if bloco not in lista:

                        lista.append(
                            bloco
                        )

        return resultado

    # ==================================================
    # PROFESSORES ELEGÍVEIS
    # ==================================================

    def _professores_elegiveis(
        self,
        alvo,
    ):

        resultado = set()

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

            componente_prof = self._norm(
                getattr(
                    professor,
                    "componente",
                    None,
                )
            )

            especialidade_prof = self._norm(
                getattr(
                    professor,
                    "especialidade",
                    None,
                )
            )

            if (
                componente_prof == alvo
                or especialidade_prof == alvo
                or self.componente_para_area.get(
                    especialidade_prof
                ) == alvo
            ):

                resultado.add(
                    nome
                )

        return resultado

    # ==================================================
    # SATISFAÇÃO DOS BLOCOS CONTÍNUOS
    # ==================================================

    def _criar_satisfacao_continua(
        self,
        turma,
        alvo,
        minimo,
    ):

        blocos = (
            self._blocos_do_alvo(
                turma,
                alvo,
            )
        )

        if not blocos:

            raise ValueError(
                f"COLAR_DUPLAS: não existem "
                f"blocos de {alvo} "
                f"na turma {turma}."
            )

        janelas = []

        for dia, aulas in (
            self.aulas_por_dia.items()
        ):

            for aula_inicio in aulas:

                aula_final = (
                    aula_inicio
                    + minimo
                    - 1
                )

                if (
                    aula_final
                    not in aulas
                ):
                    continue

                janela = (
                    self.model.NewBoolVar(
                        self._nome_seguro(
                            f"colar_continua_"
                            f"{turma}_"
                            f"{alvo}_"
                            f"{dia}_"
                            f"{aula_inicio}_"
                            f"{aula_final}"
                        )
                    )
                )

                termos = []

                for bloco in blocos:

                    termos.extend(
                        self._termos_area_na_janela(
                            bloco=bloco,
                            alvo=alvo,
                            dia=dia,
                            aula_inicio=aula_inicio,
                            aula_final=aula_final,
                        )
                    )

                if not termos:

                    self.model.Add(
                        janela == 0
                    )

                else:

                    self.model.Add(
                        sum(termos)
                        >=
                        minimo
                    ).OnlyEnforceIf(
                        janela
                    )

                janelas.append(
                    janela
                )

        if not janelas:

            raise ValueError(
                f"COLAR_DUPLAS: nenhuma "
                f"janela contínua possível para "
                f"{alvo} na turma {turma}."
            )

        satisfeito = (
            self.model.NewBoolVar(
                self._nome_seguro(
                    f"satisfeito_continua_"
                    f"{turma}_{alvo}"
                )
            )
        )

        self.model.AddMaxEquality(
            satisfeito,
            janelas,
        )

        return satisfeito

    # ==================================================
    # CONSULTA DAS REGRAS DE CONTINUIDADE
    # ==================================================

    def _valor_bloco_continuo_minimo(
        self,
        alvo,
    ):

        alvo = self._norm(
            alvo
        )

        # Primeiro verifica RESTRICOES.
        for restricao in (
            self.base.restricoes
        ):

            regra = self._norm(
                restricao.regra
            )

            if regra == (
                f"{alvo}_"
                "BLOCO_CONTINUO_MINIMO"
            ):

                try:
                    return int(
                        float(
                            restricao.valor
                        )
                    )

                except (
                    TypeError,
                    ValueError,
                ):
                    return None

        # Depois verifica PADROES_PEDAGOGICOS.
        for padrao in getattr(
            self.base,
            "padroes_pedagogicos",
            [],
        ):

            if (
                self._norm(
                    padrao.componente
                ) == alvo
                and self._norm(
                    padrao.tipo
                )
                == "BLOCO_CONTINUO_MINIMO"
            ):

                try:
                    return int(
                        float(
                            padrao.valor
                        )
                    )

                except (
                    TypeError,
                    ValueError,
                ):
                    return None

        return None

    # ==================================================
    # BLOCOS DAS ÁREAS
    # ==================================================

    def _blocos_do_alvo(
        self,
        turma,
        alvo,
    ):

        resultado = []

        for bloco in (
            self.base.blocos
        ):

            if (
                self._norm(
                    bloco.turma
                )
                !=
                self._norm(
                    turma
                )
            ):
                continue

            if self._bloco_pertence_ao_alvo(
                bloco,
                alvo,
            ):

                resultado.append(
                    bloco
                )

        return resultado

    def _componente_pertence_ao_alvo(
        self,
        componente,
        alvo,
    ):

        componente = self._norm(
            componente
        )

        alvo = self._norm(
            alvo
        )

        if componente == alvo:
            return True

        return (
            self.componente_para_area.get(
                componente
            )
            == alvo
        )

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

        for componente in componentes:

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

    # ==================================================
    # MATEMÁTICA DA JANELA
    # ==================================================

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
                self._parse_slot(
                    slot_id
                )
            )

            if slot_dia != dia:
                continue

            coeficiente = (
                self._coeficiente_area_na_janela(
                    bloco=bloco,
                    alvo=alvo,
                    bloco_inicio=slot_aula,
                    janela_inicio=aula_inicio,
                    janela_final=aula_final,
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
    # MAPAS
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

            mapa[chave].add(
                professor
            )

        return mapa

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

        return dict(
            mapa
        )

    # ==================================================
    # UTIL
    # ==================================================

    def _ativo(
        self,
        valor,
    ):

        return (
            self._norm(
                valor
            )
            in self.VALORES_ATIVOS
        )

    def _parse_slot(
        self,
        slot_id,
    ):

        dia, aula = str(
            slot_id
        ).split("_")

        return (
            self._norm(
                dia
            ),
            int(
                float(
                    aula
                )
            ),
        )

    def _norm(
        self,
        valor,
    ):

        if valor is None:
            return ""

        return (
            str(
                valor
            )
            .strip()
            .upper()
        )

    def _nome_seguro(
        self,
        texto,
    ):

        return (
            str(
                texto
            )
            .replace(" ", "_")
            .replace("+", "_")
            .replace("-", "_")
            .replace("/", "_")
        )