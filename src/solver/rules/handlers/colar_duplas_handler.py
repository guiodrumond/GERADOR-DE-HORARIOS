import logging
from collections import defaultdict


class ColarDuplasHandler:
    """
    Regra pedagógica: COLAR_DUPLAS

    Exemplo na planilha:
        MEST | COLAR_DUPLAS | S

    Regra:

    1. Atua apenas no componente/área configurado.
    2. Atua apenas em professores com CH 25 ou 26.
    3. Considera blocos de exatamente 2 aulas.
    4. Organiza os blocos por PROFESSOR e por TURMA.
    5. Havendo pelo menos duas turmas diferentes,
       exige pelo menos UMA ocorrência de:

           Turma A, Turma A, Turma B, Turma B

       ou:

           Turma B, Turma B, Turma A, Turma A

       formando 4 aulas consecutivas no mesmo dia.

    IMPORTANTE:

    Se uma turma possuir dois blocos, por exemplo:

        1MMD01_MAT_A
        1MMD01_MAT_B

    basta UM desses blocos participar da colagem.

    O outro bloco continua livre para ser distribuído normalmente,
    inclusive respeitando DIAS_DIFERENTES.

    A regra não obriga todas as duplas do professor a ficarem juntas.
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

    # ==================================================
    # REGRA PRINCIPAL
    # ==================================================

    def apply(self, regra):

        valor = self._norm(regra.valor)

        if valor not in self.VALORES_ATIVOS:
            return 0

        alvo = self._norm(regra.alvo)

        logging.info(
            "Aplicando COLAR_DUPLAS para %s "
            "(professores CH 25/26)...",
            alvo,
        )

        estrutura = (
            self._blocos_por_professor_e_turma(
                alvo
            )
        )

        quantidade = 0
        regulados = 0

        for professor, turmas_blocos in sorted(
            estrutura.items()
        ):

            turmas = sorted(
                turmas_blocos.keys()
            )

            if len(turmas) < 2:

                logging.info(
                    "COLAR_DUPLAS: %s ignorado. "
                    "Somente %s turma(s) elegível(is).",
                    professor,
                    len(turmas),
                )

                continue

            candidatos = (
                self._criar_candidatos_do_professor(
                    professor=professor,
                    turmas_blocos=turmas_blocos,
                    alvo=alvo,
                )
            )

            if not candidatos:

                raise ValueError(
                    f"COLAR_DUPLAS = S para {alvo}, "
                    f"mas o professor {professor} "
                    f"(CH 25/26) não possui nenhuma "
                    f"combinação possível de duas turmas "
                    f"em 4 aulas consecutivas."
                )

            # Pelo menos UMA colagem precisa acontecer.
            self.model.Add(
                sum(candidatos) >= 1
            )

            quantidade += 1
            regulados += 1

            total_blocos = sum(
                len(blocos)
                for blocos
                in turmas_blocos.values()
            )

            logging.info(
                "COLAR_DUPLAS: %s com %s turmas, "
                "%s blocos de 2 e %s candidatos "
                "de colagem.",
                professor,
                len(turmas),
                total_blocos,
                len(candidatos),
            )

        logging.info(
            "COLAR_DUPLAS %s aplicado a %s "
            "professor(es) CH 25/26.",
            alvo,
            regulados,
        )

        return quantidade

    # ==================================================
    # ESTRUTURA:
    # PROFESSOR -> TURMA -> BLOCOS DE 2
    # ==================================================

    def _blocos_por_professor_e_turma(
        self,
        alvo,
    ):

        professores_elegiveis = (
            self._professores_ch_25_26()
        )

        resultado = defaultdict(
            lambda: defaultdict(list)
        )

        for bloco in self.base.blocos:

            try:
                tamanho = int(
                    float(bloco.tamanho)
                )

            except (TypeError, ValueError):
                continue

            # Só trabalhamos com duplas.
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

                componente_norm = self._norm(
                    componente
                )

                chave = (
                    turma,
                    componente_norm,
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
                        not in professores_elegiveis
                    ):
                        continue

                    blocos_da_turma = (
                        resultado[
                            professor
                        ][
                            turma
                        ]
                    )

                    # Evita inserir o mesmo bloco
                    # mais de uma vez.
                    if bloco not in blocos_da_turma:

                        blocos_da_turma.append(
                            bloco
                        )

        return resultado

    # ==================================================
    # PROFESSORES CH 25/26
    # ==================================================

    def _professores_ch_25_26(
        self,
    ):

        resultado = set()

        for professor in self.base.professores:

            nome = self._norm(
                professor.nome
            )

            if nome in self.INVALIDOS:
                continue

            try:
                carga_horaria = int(
                    float(
                        professor.carga_horaria
                    )
                )

            except (TypeError, ValueError):
                continue

            if carga_horaria in {
                25,
                26,
            }:

                resultado.add(
                    nome
                )

        return resultado

    # ==================================================
    # CANDIDATOS POR PROFESSOR
    # ==================================================

    def _criar_candidatos_do_professor(
        self,
        professor,
        turmas_blocos,
        alvo,
    ):
        """
        Primeiro escolhe DUAS TURMAS diferentes.

        Depois testa as combinações entre os blocos
        de 2 existentes nessas duas turmas.

        Exemplo:

            1MMD01:
                MAT_A
                MAT_B

            1MMD02:
                MAT_A
                MAT_B

        Combinações possíveis:

            01_A + 02_A
            01_A + 02_B
            01_B + 02_A
            01_B + 02_B

        Em ambas as ordens.
        """

        candidatos = []

        turmas = sorted(
            turmas_blocos.keys()
        )

        for i in range(
            len(turmas)
        ):

            for j in range(
                i + 1,
                len(turmas),
            ):

                turma_a = turmas[i]
                turma_b = turmas[j]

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

                # Agora combinamos apenas blocos
                # pertencentes às duas turmas escolhidas.
                for bloco_a in blocos_a:

                    for bloco_b in blocos_b:

                        # A seguido de B.
                        candidatos.extend(
                            self._candidatos_ordem(
                                professor=professor,
                                bloco_primeiro=bloco_a,
                                bloco_segundo=bloco_b,
                                alvo=alvo,
                            )
                        )

                        # B seguido de A.
                        candidatos.extend(
                            self._candidatos_ordem(
                                professor=professor,
                                bloco_primeiro=bloco_b,
                                bloco_segundo=bloco_a,
                                alvo=alvo,
                            )
                        )

        return candidatos

    # ==================================================
    # CANDIDATOS DE 4 AULAS CONSECUTIVAS
    # ==================================================

    def _candidatos_ordem(
        self,
        professor,
        bloco_primeiro,
        bloco_segundo,
        alvo,
    ):
        """
        Os blocos têm tamanho 2.

        Se o primeiro começa em:

            SEG_1

        o segundo precisa começar em:

            SEG_3

        produzindo:

            aulas 1, 2, 3 e 4

        Da mesma forma:

            SEG_2 + SEG_4 -> aulas 2 a 5
            SEG_3 + SEG_5 -> aulas 3 a 6
        """

        resultado = []

        vars_primeiro = (
            self.variables.get(
                bloco_primeiro.id,
                {},
            )
        )

        vars_segundo = (
            self.variables.get(
                bloco_segundo.id,
                {},
            )
        )

        for (
            slot_primeiro,
            var_primeiro,
        ) in vars_primeiro.items():

            dia, aula = self._parse_slot(
                slot_primeiro
            )

            slot_segundo = (
                f"{dia}_{aula + 2}"
            )

            var_segundo = (
                vars_segundo.get(
                    slot_segundo
                )
            )

            if var_segundo is None:
                continue

            nome_variavel = (
                "colar_duplas__"
                f"{self._nome_seguro(alvo)}__"
                f"{self._nome_seguro(professor)}__"
                f"{self._nome_seguro(bloco_primeiro.id)}__"
                f"{self._nome_seguro(bloco_segundo.id)}__"
                f"{dia}_{aula}"
            )

            juntos = (
                self.model.NewBoolVar(
                    nome_variavel
                )
            )

            # juntos = primeiro AND segundo

            self.model.Add(
                juntos
                <=
                var_primeiro
            )

            self.model.Add(
                juntos
                <=
                var_segundo
            )

            self.model.Add(
                juntos
                >=
                var_primeiro
                + var_segundo
                - 1
            )

            resultado.append(
                juntos
            )

        return resultado

    # ==================================================
    # ATRIBUIÇÕES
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

    # ==================================================
    # COMPONENTES E ÁREAS
    # ==================================================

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

        # Exemplo direto:
        #
        # componente = MEST
        # alvo = MEST

        if componente == alvo:
            return True

        # Exemplo por sigla:
        #
        # componente = MAT
        # componente_para_area[MAT] = MEST

        return (
            self.componente_para_area.get(
                componente
            )
            ==
            alvo
        )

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

    # ==================================================
    # UTILITÁRIOS
    # ==================================================

    def _parse_slot(
        self,
        slot_id,
    ):

        partes = (
            slot_id.split("_")
        )

        dia = partes[0]

        aula = int(
            float(
                partes[1]
            )
        )

        return (
            dia,
            aula,
        )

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