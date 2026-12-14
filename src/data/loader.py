import pandas as pd
import logging

from src.domain.database import BaseDados

from src.domain.models import (
    Curso,
    Turma,
    Professor,
    Especialidade,
    Peso,
    Restricao,
    Atribuicao,
    ParPedagogico,
    PadraoPedagogico,
    Slot,
    AreaCurso,
    AfinidadeArea,
    Planejamento,
    AtividadeAvulsa,
    AtividadeMagnetica,
)


class ExcelLoader:

    def __init__(
        self,
        filepath,
    ):
        self.filepath = filepath

    # ==================================================
    # APOIO
    # ==================================================

    @staticmethod
    def _texto_opcional(
        row,
        coluna,
        maiusculo=False,
    ):
        """
        Lê uma coluna opcional da linha.

        Retorna None se:
        - a coluna não existir;
        - o valor estiver vazio;
        - o valor for NaN.
        """

        if coluna not in row.index:
            return None

        valor = row[coluna]

        if pd.isna(valor):
            return None

        texto = str(
            valor
        ).strip()

        if not texto:
            return None

        return (
            texto.upper()
            if maiusculo
            else texto
        )

    @staticmethod
    def _inteiro_opcional(
        row,
        coluna,
    ):
        """
        Lê um inteiro opcional.

        Retorna None quando a célula está vazia.
        """

        if coluna not in row.index:
            return None

        valor = row[coluna]

        if pd.isna(
            valor
        ):
            return None

        try:

            return int(
                float(
                    valor
                )
            )

        except (
            TypeError,
            ValueError,
        ):

            return None

    # ==================================================
    # PLANEJAMENTOS
    # ==================================================

    def _carregar_planejamentos(
        self,
        df_plan,
    ):
        planejamentos = []

        df_plan = (
            df_plan.dropna(
                how="all"
            )
        )

        for _, row in (
            df_plan.iterrows()
        ):

            nome = (
                self._texto_opcional(
                    row,
                    "Reuniao",
                )
            )

            tamanho = (
                row["Tamanho"]
                if "Tamanho"
                in row.index
                else None
            )

            if (
                not nome
                or pd.isna(
                    tamanho
                )
            ):
                continue

            planejamentos.append(
                Planejamento(
                    nome=nome,
                    tamanho=int(
                        float(
                            tamanho
                        )
                    ),
                    ano=(
                        self._texto_opcional(
                            row,
                            "Anos_atuacao",
                        )
                    ),
                    area=(
                        self._texto_opcional(
                            row,
                            "Area",
                        )
                    ),
                    componente=(
                        self._texto_opcional(
                            row,
                            "Componente",
                        )
                    ),
                    especialidade=(
                        self._texto_opcional(
                            row,
                            "Especialidade",
                        )
                    ),
                    grupo=(
                        self._texto_opcional(
                            row,
                            "Grupo",
                            maiusculo=True,
                        )
                    ),
                )
            )

        sem_grupo = [
            p.nome
            for p
            in planejamentos
            if not p.grupo
        ]

        if sem_grupo:

            logging.warning(
                f"⚠️ Reuniões sem GRUPO "
                f"definido "
                f"({len(sem_grupo)}): "
                f"{', '.join(sem_grupo)}"
            )

        logging.info(
            f"✅ Planejamentos carregados: "
            f"{len(planejamentos)}"
        )

        return planejamentos

    # ==================================================
    # ATIVIDADES AVULSAS
    # ==================================================

    def _carregar_atividades_avulsas(
        self,
        df_avulsas,
    ):
        """
        Carrega atividades avulsas no formato:

        Professor
        Atividade
        Aulas
        Dia
        Aula_Inicial

        Existem dois modos:

        FIXA
        ----
        Dia e Aula_Inicial estão preenchidos.

        LIVRE
        -----
        Dia e Aula_Inicial estão vazios.

        O Solver deverá escolher uma janela
        contínua com o tamanho indicado em Aulas.
        """

        atividades = []

        if (
            df_avulsas is None
            or df_avulsas.empty
        ):

            logging.info(
                "✅ Atividades avulsas "
                "carregadas: 0"
            )

            return atividades

        df_avulsas = (
            df_avulsas.dropna(
                how="all"
            )
        )

        fixas = 0
        livres = 0
        invalidas = 0

        for indice, row in (
            df_avulsas.iterrows()
        ):

            professor = (
                self._texto_opcional(
                    row,
                    "Professor",
                )
            )

            atividade = (
                self._texto_opcional(
                    row,
                    "Atividade",
                )
            )

            aulas = (
                self._inteiro_opcional(
                    row,
                    "Aulas",
                )
            )

            dia = (
                self._texto_opcional(
                    row,
                    "Dia",
                    maiusculo=True,
                )
            )

            aula_inicial = (
                self._inteiro_opcional(
                    row,
                    "Aula_Inicial",
                )
            )

            # ------------------------------------------
            # LINHA SEM INFORMAÇÃO ESSENCIAL
            # ------------------------------------------

            if (
                not professor
                or not atividade
                or aulas is None
            ):

                invalidas += 1

                logging.warning(
                    f"⚠️ Atividade avulsa "
                    f"ignorada na linha "
                    f"{indice + 2}: "
                    f"Professor, Atividade e Aulas "
                    f"são obrigatórios."
                )

                continue

            # ------------------------------------------
            # DURAÇÃO
            # ------------------------------------------

            if aulas <= 0:

                invalidas += 1

                logging.warning(
                    f"⚠️ Atividade avulsa "
                    f"ignorada na linha "
                    f"{indice + 2}: "
                    f"Aulas deve ser maior que zero. "
                    f"Valor recebido: {aulas}."
                )

                continue

            # ------------------------------------------
            # FIXA OU LIVRE
            # ------------------------------------------

            if (
                (dia is None)
                != (aula_inicial is None)
            ):

                invalidas += 1

                logging.warning(
                    f"⚠️ Atividade avulsa "
                    f"ignorada na linha "
                    f"{indice + 2}: "
                    f"Dia e Aula_Inicial devem ser "
                    f"preenchidos juntos ou ambos "
                    f"deixados vazios."
                )

                continue

            # ------------------------------------------
            # VALIDAÇÃO DA ATIVIDADE FIXA
            # ------------------------------------------

            if (
                dia is not None
                and aula_inicial is not None
            ):

                aula_final = (
                    aula_inicial
                    + aulas
                    - 1
                )

                if (
                    aula_inicial < 1
                    or aula_final > 6
                ):

                    invalidas += 1

                    logging.warning(
                        f"⚠️ Atividade avulsa "
                        f"ignorada na linha "
                        f"{indice + 2}: "
                        f"janela {dia}_"
                        f"{aula_inicial} até "
                        f"{dia}_{aula_final} "
                        f"está fora das aulas 1 a 6."
                    )

                    continue

                fixas += 1

            else:

                livres += 1

            # ------------------------------------------
            # OBJETO
            # ------------------------------------------

            atividades.append(
                AtividadeAvulsa(
                    professor=professor,
                    atividade=atividade,
                    aulas=aulas,
                    dia=dia,
                    aula_inicial=aula_inicial,
                )
            )

        logging.info(
            f"✅ Atividades avulsas "
            f"carregadas: "
            f"{len(atividades)} "
            f"(fixas={fixas}, "
            f"livres={livres}, "
            f"ignoradas={invalidas})."
        )

        return atividades

    # ==================================================
    # ATIVIDADES MAGNÉTICAS
    # ==================================================

    def _carregar_atividades_magneticas(
        self,
        df_magneticas,
    ):
        """
        Carrega atividades magnéticas no formato:

        Professor
        Atividade
        Aulas
        Polaridade

        O campo Aulas representa a quantidade
        semanal de períodos magnéticos daquele
        professor.

        Não representa necessariamente um bloco
        contínuo.

        V1 do Magneto:

        Polaridade = 1
            atividade atrativa e processada
            normalmente.

        Polaridade = 0
            reservada para futura implementação
            da repulsão. O registro é carregado,
            mas não será magnetizado na V1.

        Valores diferentes de 0 e 1 são inválidos.
        """

        atividades = []

        if (
            df_magneticas is None
            or df_magneticas.empty
        ):

            logging.info(
                "✅ Atividades magnéticas "
                "carregadas: 0"
            )

            return atividades

        df_magneticas = (
            df_magneticas.dropna(
                how="all"
            )
        )

        atrativas = 0
        futuras_repulsivas = 0
        invalidas = 0

        for indice, row in (
            df_magneticas.iterrows()
        ):

            professor = (
                self._texto_opcional(
                    row,
                    "Professor",
                )
            )

            atividade = (
                self._texto_opcional(
                    row,
                    "Atividade",
                )
            )

            aulas = (
                self._inteiro_opcional(
                    row,
                    "Aulas",
                )
            )

            polaridade = (
                self._inteiro_opcional(
                    row,
                    "Polaridade",
                )
            )

            # ------------------------------------------
            # CAMPOS OBRIGATÓRIOS
            # ------------------------------------------

            if (
                not professor
                or not atividade
                or aulas is None
                or polaridade is None
            ):

                invalidas += 1

                logging.warning(
                    f"⚠️ Atividade magnética "
                    f"ignorada na linha "
                    f"{indice + 2}: "
                    f"Professor, Atividade, Aulas "
                    f"e Polaridade são obrigatórios."
                )

                continue

            # ------------------------------------------
            # QUANTIDADE DE AULAS
            # ------------------------------------------

            if aulas <= 0:

                invalidas += 1

                logging.warning(
                    f"⚠️ Atividade magnética "
                    f"ignorada na linha "
                    f"{indice + 2}: "
                    f"Aulas deve ser maior que zero. "
                    f"Valor recebido: {aulas}."
                )

                continue

            # ------------------------------------------
            # LIMITE DA SEMANA
            # ------------------------------------------
            #
            # A grade atual possui 30 slots semanais.
            # Não faz sentido um registro individual
            # solicitar mais períodos que a quantidade
            # completa de slots disponíveis.
            # ------------------------------------------

            if aulas > 30:

                invalidas += 1

                logging.warning(
                    f"⚠️ Atividade magnética "
                    f"ignorada na linha "
                    f"{indice + 2}: "
                    f"Aulas={aulas} ultrapassa "
                    f"os 30 slots semanais."
                )

                continue

            # ------------------------------------------
            # POLARIDADE
            # ------------------------------------------

            if polaridade not in (
                0,
                1,
            ):

                invalidas += 1

                logging.warning(
                    f"⚠️ Atividade magnética "
                    f"ignorada na linha "
                    f"{indice + 2}: "
                    f"Polaridade deve ser 0 ou 1. "
                    f"Valor recebido: {polaridade}."
                )

                continue

            # ------------------------------------------
            # OBJETO
            # ------------------------------------------

            atividade_magnetica = (
                AtividadeMagnetica(
                    professor=professor,
                    atividade=atividade,
                    aulas=aulas,
                    polaridade=polaridade,
                )
            )

            atividades.append(
                atividade_magnetica
            )

            if atividade_magnetica.atrativa:

                atrativas += 1

            else:

                futuras_repulsivas += 1

        # ==================================================
        # DIAGNÓSTICO DOS GRUPOS MAGNÉTICOS
        # ==================================================

        grupos = {}

        for atividade in (
            atividades
        ):

            if not atividade.atrativa:
                continue

            nome_grupo = (
                str(
                    atividade.atividade
                )
                .strip()
            )

            if nome_grupo not in grupos:

                grupos[
                    nome_grupo
                ] = []

            grupos[
                nome_grupo
            ].append(
                atividade.professor
            )

        logging.info(
            f"✅ Atividades magnéticas "
            f"carregadas: "
            f"{len(atividades)} "
            f"(atração={atrativas}, "
            f"polaridade 0={futuras_repulsivas}, "
            f"ignoradas={invalidas})."
        )

        if grupos:

            logging.info(
                f"🧲 Campos magnéticos "
                f"atrativos carregados: "
                f"{len(grupos)}"
            )

            for (
                nome_grupo,
                professores,
            ) in sorted(
                grupos.items()
            ):

                logging.info(
                    f"🧲 {nome_grupo}: "
                    f"{len(professores)} "
                    f"professor(es)."
                )

        return atividades

    # ==================================================
    # LOAD
    # ==================================================

    def load(
        self,
    ):
        logging.info(
            f"Carregando dados do arquivo: "
            f"{self.filepath}"
        )

        try:

            xl = pd.ExcelFile(
                self.filepath
            )

            df_config = (
                pd.read_excel(
                    xl,
                    sheet_name="CONFIG",
                )
            )

            config_dict = (
                df_config
                .set_index(
                    df_config.columns[0]
                )[
                    df_config.columns[1]
                ]
                .to_dict()
            )

            dfs = {

                "CURSOS": pd.read_excel(
                    xl,
                    sheet_name="CURSOS",
                ),

                "TURMAS": pd.read_excel(
                    xl,
                    sheet_name="TURMAS",
                ),

                "PROFESSORES": pd.read_excel(
                    xl,
                    sheet_name="PROFESSORES",
                ),

                "ESPEC": pd.read_excel(
                    xl,
                    sheet_name="ESPECIALIDADES",
                ),

                "PESOS": pd.read_excel(
                    xl,
                    sheet_name="PESOS",
                ),

                "REST": pd.read_excel(
                    xl,
                    sheet_name="RESTRICOES",
                ),

                "ATRIB": pd.read_excel(
                    xl,
                    sheet_name="ATRIBUICOES",
                ),

                "PARES": pd.read_excel(
                    xl,
                    sheet_name="PARES_PEDAGOGICOS",
                ),

                "PADROES": pd.read_excel(
                    xl,
                    sheet_name="PADROES_PEDAGOGICOS",
                ),

                "SLOTS": pd.read_excel(
                    xl,
                    sheet_name="SLOTS",
                ),

                "AREAS": pd.read_excel(
                    xl,
                    sheet_name="AREAS",
                ),

                "AFINIDADE": pd.read_excel(
                    xl,
                    sheet_name="AFINIDADE_AREAS",
                ),

                "PLAN": pd.read_excel(
                    xl,
                    sheet_name="PLANEJAMENTO",
                ),

                "AVULSAS": (
                    pd.read_excel(
                        xl,
                        sheet_name=(
                            "ATIVIDADES_AVULSAS"
                        ),
                    )
                    if "ATIVIDADES_AVULSAS"
                    in xl.sheet_names
                    else pd.DataFrame()
                ),

                "MAGNETICAS": (
                    pd.read_excel(
                        xl,
                        sheet_name=(
                            "ATIVIDADES_MAGNETICAS"
                        ),
                    )
                    if "ATIVIDADES_MAGNETICAS"
                    in xl.sheet_names
                    else pd.DataFrame()
                ),
            }

            mapeamento = {

                "TURMAS": {
                    "Turma": "codigo",
                    "Curso": "curso",
                    "Padrao_FTP": "padrao_ftp",
                    "Ativa": "ativa",
                    "Ano": "ano",
                },

                "CURSOS": {
                    "Nome_Curso": "nome_curso",
                    "Curso": "codigo",
                    "Especialidade_FTP": (
                        "especialidade_ftp"
                    ),
                    "Padrao_FTP": "padrao_ftp",
                },

                "PROFESSORES": {
                    "Professor": "nome",
                    "Especialidade": (
                        "especialidade"
                    ),
                    "Componente": "componente",
                    "Anos_atuacao": (
                        "anos_atuacao"
                    ),
                    "Area": "area",
                    "CH": "carga_horaria",
                    "Plan_Ind": "plan_ind",
                    "Max_Dias": "max_dias",
                    "Ativo": "ativo",
                },

                "ESPEC": {
                    "Id": "id",
                    "Ano": "ano",
                    "Componente": (
                        "componente"
                    ),
                    "Especialidade": "nome",
                    "Sigla": "sigla",
                    "Aulas": "aulas",
                },

                "PESOS": {
                    "Objetivo": "objetivo",
                    "Nível": "nivel",
                    "Peso": "peso",
                },

                "REST": {
                    "Regra": "regra",
                    "Valor": "valor",
                },

                "ATRIB": {
                    "Turma": "turma",
                    "Especialidade": (
                        "especialidade"
                    ),
                    "Professor": "professor",
                },

                "PARES": {
                    "Par": "codigo",
                    "Ano": "ano",
                    "Especialidade_1": (
                        "especialidade_1"
                    ),
                    "Especialidade_2": (
                        "especialidade_2"
                    ),
                },

                "PADROES": {
                    "Componente": (
                        "componente"
                    ),
                    "Tipo": "tipo",
                    "Valor": "valor",
                },

                "SLOTS": {
                    "Dia": "dia",
                    "Aula": "aula",
                },

                "AREAS": {
                    "Curso": "curso",
                    "Area": "area",
                },

                "AFINIDADE": {
                    "Área A": "area_a",
                    "Área B": "area_b",
                    "Custo": "custo",
                },
            }

            dados_prontos = {}

            for (
                chave,
                df,
            ) in dfs.items():

                # PLAN, AVULSAS e MAGNETICAS
                # possuem carregadores próprios.
                if chave in (
                    "PLAN",
                    "AVULSAS",
                    "MAGNETICAS",
                ):
                    continue

                if chave in mapeamento:

                    df = df.rename(
                        columns=(
                            mapeamento[
                                chave
                            ]
                        )
                    )

                    # ==================================
                    # BLINDAGEM CONTRA SUJEIRA DO EXCEL
                    # ==================================

                    colunas_validas = [
                        c
                        for c
                        in mapeamento[
                            chave
                        ].values()
                        if c
                        in df.columns
                    ]

                    df = df[
                        colunas_validas
                    ]

                    df = df.dropna(
                        how="all"
                    )

                    df = df.where(
                        pd.notnull(
                            df
                        ),
                        None,
                    )

                    dados_prontos[
                        chave
                    ] = [
                        row.to_dict()
                        for _, row
                        in df.iterrows()
                    ]

            # ==================================================
            # CARGA DAS FONTES COM PARSER PRÓPRIO
            # ==================================================

            planejamentos = (
                self._carregar_planejamentos(
                    dfs[
                        "PLAN"
                    ]
                )
            )

            atividades_avulsas = (
                self._carregar_atividades_avulsas(
                    dfs[
                        "AVULSAS"
                    ]
                )
            )

            atividades_magneticas = (
                self._carregar_atividades_magneticas(
                    dfs[
                        "MAGNETICAS"
                    ]
                )
            )

            # ==================================================
            # BASE
            # ==================================================

            base = BaseDados(

                config=config_dict,

                cursos=[
                    Curso(**d)
                    for d
                    in dados_prontos[
                        "CURSOS"
                    ]
                ],

                turmas=[
                    Turma(**d)
                    for d
                    in dados_prontos[
                        "TURMAS"
                    ]
                ],

                especialidades=[
                    Especialidade(**d)
                    for d
                    in dados_prontos[
                        "ESPEC"
                    ]
                ],

                pares_pedagogicos=[
                    ParPedagogico(**d)
                    for d
                    in dados_prontos[
                        "PARES"
                    ]
                ],

                padroes_pedagogicos=[
                    PadraoPedagogico(**d)
                    for d
                    in dados_prontos[
                        "PADROES"
                    ]
                ],

                restricoes=[
                    Restricao(**d)
                    for d
                    in dados_prontos[
                        "REST"
                    ]
                ],

                atribuicoes=[
                    Atribuicao(**d)
                    for d
                    in dados_prontos[
                        "ATRIB"
                    ]
                ],

                slots=[
                    Slot(**d)
                    for d
                    in dados_prontos[
                        "SLOTS"
                    ]
                ],

                professores=[
                    Professor(
                        **{
                            **d,
                            "plan_ind": int(
                                float(
                                    d.get(
                                        "plan_ind"
                                    )
                                    or 0
                                )
                            ),
                        }
                    )
                    for d
                    in dados_prontos[
                        "PROFESSORES"
                    ]
                ],

                pesos=[
                    Peso(**d)
                    for d
                    in dados_prontos[
                        "PESOS"
                    ]
                ],

                areas=[
                    AreaCurso(**d)
                    for d
                    in dados_prontos[
                        "AREAS"
                    ]
                ],

                afinidade_areas=[
                    AfinidadeArea(**d)
                    for d
                    in dados_prontos[
                        "AFINIDADE"
                    ]
                ],

                planejamentos=(
                    planejamentos
                ),

                atividades_avulsas=(
                    atividades_avulsas
                ),

                atividades_magneticas=(
                    atividades_magneticas
                ),

            )


            logging.info(
                "✅ Base de dados perfeitamente "
                "mapeada e carregada."
            )

            return base

        except Exception as e:

            logging.error(
                f"Erro fatal no "
                f"mapeamento do Excel: {e}"
            )

            import traceback

            logging.error(
                traceback.format_exc()
            )

            return None

    # ==================================================
    # DISPONIBILIDADE
    # ==================================================

    def load_disponibilidade(
        self,
        base,
        filepath,
    ):
        try:

            df = pd.read_excel(
                filepath,
                sheet_name="DISPONIBILIDADE",
            )

            disponibilidade = {}

            horarios = [
                c
                for c
                in df.columns
                if c != "Professor"
            ]

            for _, row in (
                df.iterrows()
            ):

                if pd.isna(
                    row["Professor"]
                ):
                    continue

                prof = str(
                    row["Professor"]
                ).strip()

                slots_bloqueados = [
                    str(
                        h
                    )
                    .strip()
                    .replace(
                        " ",
                        "_",
                    )

                    for h in horarios

                    if str(
                        row[h]
                    )
                    .strip()
                    .upper()
                    == "X"
                ]

                if slots_bloqueados:

                    disponibilidade[
                        prof
                    ] = slots_bloqueados

            base.disponibilidade = (
                disponibilidade
            )

            logging.info(
                f"✅ Disponibilidade carregada "
                f"para "
                f"{len(disponibilidade)} "
                f"professores."
            )

        except Exception as e:

            logging.warning(
                f"⚠️ Aba 'DISPONIBILIDADE' "
                f"não encontrada: {e}"
            )