from pathlib import Path


from openpyxl import Workbook


from src.export.excel_styles import ExcelStyles
from src.export.dashboard_exporter import DashboardExporter


class ExcelExporter:


    def __init__(
        self,
        base,
        solver=None,
        tempo_decorrido=0.0,
        analise_areas=None,
    ):
        self.base = base
        self.solver = solver
        self.tempo_decorrido = tempo_decorrido
        self.analise_areas = analise_areas


        # Mapas auxiliares para cruzar
        # siglas, áreas e professores.
        self.componente_para_grupo = (
            self._criar_mapa_componente_grupo()
        )


        self.professores_por_area = (
            self._criar_mapa_professores_por_area()
        )


    # ==================================================
    # EXPORTAÇÃO PRINCIPAL
    # ==================================================


    def export(
        self,
        grid,
        caminho_saida: str,
    ):


        caminho = Path(
            caminho_saida
        )


        caminho.parent.mkdir(
            parents=True,
            exist_ok=True,
        )


        workbook = Workbook()


        aba_padrao = (
            workbook.active
        )


        workbook.remove(
            aba_padrao
        )


        # ==================================================
        # 1. RESUMO
        # ==================================================


        sheet_dashboard = (
            workbook.create_sheet(
                title="RESUMO",
                index=0,
            )
        )


        dashboard = (
            DashboardExporter(
                base=self.base,
                solver=self.solver,
                tempo_decorrido=self.tempo_decorrido,
                analise_areas=self.analise_areas,
            )
        )


        dashboard.export(
            sheet_dashboard
        )


        # ==================================================
        # 2. TURMAS
        # ==================================================


        sheet_turmas = (
            workbook.create_sheet(
                title="TURMAS"
            )
        )


        self._write_turmas_sheet(
            sheet=sheet_turmas,
            grid=grid,
        )


        # ==================================================
        # 3. PROFESSORES
        # ==================================================


        sheet_professores = (
            workbook.create_sheet(
                title="PROFESSORES"
            )
        )


        self._write_professores_sheet(
            sheet=sheet_professores,
            grid=grid,
        )


        # ==================================================
        # 4. REUNIÕES COLETIVAS
        # ==================================================


        sheet_reunioes = (
            workbook.create_sheet(
                title="REUNIÕES COLETIVAS"
            )
        )


        self._write_reunioes_sheet(
            sheet=sheet_reunioes,
            grid=grid,
        )


        # ==================================================
        # 5. MAGNETO
        # ==================================================


        sheet_magneto = (
            workbook.create_sheet(
                title="MAGNETO"
            )
        )


        self._write_magneto_sheet(
            sheet=sheet_magneto,
            grid=grid,
        )


        workbook.save(
            caminho
        )


        return caminho


    # ==================================================
    # ABA TURMAS
    # ==================================================


    def _write_turmas_sheet(
        self,
        sheet,
        grid,
    ):


        dias = self._dias()
        aulas = self._aulas()


        self._setup_general_sheet(
            sheet
        )


        current_row = 1


        for turma in (
            self._turmas_ativas()
        ):


            current_row = (
                self._write_turma_table(
                    sheet=sheet,
                    grid=grid,
                    turma=turma.codigo,
                    dias=dias,
                    aulas=aulas,
                    start_row=current_row,
                )
            )


            current_row += 2


    # ==================================================
    # ABA PROFESSORES
    # ==================================================


    def _write_professores_sheet(
        self,
        sheet,
        grid,
    ):


        dias = self._dias()
        aulas = self._aulas()


        self._setup_general_sheet(
            sheet
        )


        professores = (
            self._professores_do_grid(
                grid
            )
        )


        current_row = 1


        for professor in (
            professores
        ):


            current_row = (
                self._write_professor_table(
                    sheet=sheet,
                    grid=grid,
                    professor=professor,
                    dias=dias,
                    aulas=aulas,
                    start_row=current_row,
                )
            )


            current_row += 2


    # ==================================================
    # TABELA DE TURMA
    # ==================================================


    def _write_turma_table(
        self,
        sheet,
        grid,
        turma,
        dias,
        aulas,
        start_row,
    ):


        total_colunas = (
            len(dias) + 1
        )


        sheet.merge_cells(
            start_row=start_row,
            start_column=1,
            end_row=start_row,
            end_column=total_colunas,
        )


        title_cell = sheet.cell(
            row=start_row,
            column=1,
            value=f"HORÁRIO {turma}",
        )


        ExcelStyles.apply_title(
            title_cell
        )


        sheet.row_dimensions[
            start_row
        ].height = 28


        header_row = (
            start_row + 1
        )


        self._write_header(
            sheet=sheet,
            dias=dias,
            row=header_row,
        )


        body_start = (
            start_row + 2
        )


        for (
            row_offset,
            aula,
        ) in enumerate(
            aulas
        ):


            row = (
                body_start
                + row_offset
            )


            aula_cell = sheet.cell(
                row=row,
                column=1,
                value=aula,
            )


            ExcelStyles.apply_aula_cell(
                aula_cell
            )


            sheet.row_dimensions[
                row
            ].height = 45


            for (
                col_offset,
                dia,
            ) in enumerate(
                dias,
                start=2,
            ):


                cell_data = grid.get(
                    turma,
                    dia,
                    aula,
                )


                texto = ""
                grupo = None


                if cell_data:


                    componente = (
                        cell_data.texto
                    )


                    professor = (
                        cell_data.professor
                    )


                    grupo = (
                        self.componente_para_grupo.get(
                            componente.upper()
                        )
                    )


                    if professor:


                        texto = (
                            f"{componente}\n"
                            f"{professor}"
                        )


                    else:


                        texto = componente


                cell = sheet.cell(
                    row=row,
                    column=col_offset,
                    value=texto,
                )


                ExcelStyles.apply_body(
                    cell,
                    texto,
                    grupo,
                )


        self._merge_blocos_turma(
            sheet=sheet,
            grid=grid,
            turma=turma,
            dias=dias,
            aulas=aulas,
            body_start=body_start,
        )


        return (
            body_start
            + len(aulas)
        )


    # ==================================================
    # TABELA DE PROFESSOR
    # ==================================================


    def _write_professor_table(
        self,
        sheet,
        grid,
        professor,
        dias,
        aulas,
        start_row,
    ):


        total_colunas = (
            len(dias) + 1
        )


        sheet.merge_cells(
            start_row=start_row,
            start_column=1,
            end_row=start_row,
            end_column=total_colunas,
        )


        title_cell = sheet.cell(
            row=start_row,
            column=1,
            value=professor,
        )


        ExcelStyles.apply_title(
            title_cell
        )


        sheet.row_dimensions[
            start_row
        ].height = 28


        header_row = (
            start_row + 1
        )


        self._write_header(
            sheet=sheet,
            dias=dias,
            row=header_row,
        )


        body_start = (
            start_row + 2
        )


        for (
            row_offset,
            aula,
        ) in enumerate(
            aulas
        ):


            row = (
                body_start
                + row_offset
            )


            aula_cell = sheet.cell(
                row=row,
                column=1,
                value=aula,
            )


            ExcelStyles.apply_aula_cell(
                aula_cell
            )


            sheet.row_dimensions[
                row
            ].height = 45


            for (
                col_offset,
                dia,
            ) in enumerate(
                dias,
                start=2,
            ):


                entradas, is_planning, bloco_id = (
                    self._entradas_professor_slot(
                        grid=grid,
                        professor=professor,
                        dia=dia,
                        aula=aula,
                    )
                )


                # ======================================
                # PLANEJAMENTO COLETIVO
                # ======================================


                if is_planning:


                    texto = "\n".join(
                        list(
                            dict.fromkeys(
                                entradas
                            )
                        )
                    )


                    grupo = (
                        "PLANEJAMENTO"
                    )


                # ======================================
                # DEMAIS OCUPAÇÕES
                # ======================================


                elif entradas:


                    texto = "\n".join(
                        entradas
                    )


                    # ----------------------------------
                    # ATIVIDADE AVULSA
                    # ----------------------------------


                    if (
                        bloco_id
                        == "ATIVIDADE"
                    ):


                        grupo = (
                            "ATIVIDADE"
                        )


                    # ----------------------------------
                    # ATIVIDADE MAGNÉTICA
                    # ----------------------------------


                    elif (
                        bloco_id
                        == "MAGNETICA"
                    ):


                        grupo = (
                            "ATIVIDADE"
                        )


                    # ----------------------------------
                    # A DEFINIR
                    # ----------------------------------


                    elif (
                        bloco_id
                        == "A_DEFINIR"
                    ):


                        grupo = (
                            "A DEFINIR"
                        )


                    # ----------------------------------
                    # INDISPONIBILIDADE
                    # ----------------------------------


                    elif (
                        bloco_id
                        == "INDISPONIVEL"
                    ):


                        grupo = (
                            "INDISPONIVEL"
                        )


                    # ----------------------------------
                    # PA / PV
                    # ----------------------------------


                    elif (
                        bloco_id
                        == "PROJETO"
                    ):


                        grupo = (
                            texto.upper()
                        )


                    # ----------------------------------
                    # AULA
                    # ----------------------------------


                    else:


                        componente = (
                            entradas[0]
                            .split(" - ")[-1]
                            .strip()
                        )


                        grupo = (
                            self
                            .componente_para_grupo
                            .get(
                                componente.upper()
                            )
                        )


                # ======================================
                # SLOT VAZIO
                # ======================================


                else:


                    texto = ""
                    grupo = None


                cell = sheet.cell(
                    row=row,
                    column=col_offset,
                    value=texto,
                )


                ExcelStyles.apply_body(
                    cell,
                    texto,
                    grupo,
                )


        return (
            body_start
            + len(aulas)
        )


    # ==================================================
    # CABEÇALHO
    # ==================================================


    def _write_header(
        self,
        sheet,
        dias,
        row,
    ):


        cell = sheet.cell(
            row=row,
            column=1,
            value="AULA",
        )


        ExcelStyles.apply_header(
            cell
        )


        for (
            coluna,
            dia,
        ) in enumerate(
            dias,
            start=2,
        ):


            cell = sheet.cell(
                row=row,
                column=coluna,
                value=dia,
            )


            ExcelStyles.apply_header(
                cell
            )


    # ==================================================
    # MERGE DOS BLOCOS DE TURMAS
    # ==================================================


    def _merge_blocos_turma(
        self,
        sheet,
        grid,
        turma,
        dias,
        aulas,
        body_start,
    ):


        for (
            col_offset,
            dia,
        ) in enumerate(
            dias,
            start=2,
        ):


            inicio = None
            chave_atual = None


            for (
                index,
                aula,
            ) in enumerate(
                aulas
            ):


                row = (
                    body_start
                    + index
                )


                cell_data = grid.get(
                    turma,
                    dia,
                    aula,
                )


                chave_merge = (
                    (
                        cell_data.bloco_id,
                        cell_data.texto,
                        cell_data.professor,
                    )
                    if cell_data
                    else None
                )


                if (
                    chave_merge is not None
                    and chave_merge
                    == chave_atual
                ):
                    continue


                if (
                    chave_atual
                    is not None
                    and inicio
                    is not None
                    and row
                    - inicio
                    > 1
                ):


                    self._merge_range(
                        sheet,
                        inicio,
                        row - 1,
                        col_offset,
                    )


                inicio = row
                chave_atual = (
                    chave_merge
                )


            ultima_row = (
                body_start
                + len(aulas)
                - 1
            )


            if (
                chave_atual
                is not None
                and inicio
                is not None
                and ultima_row
                - inicio
                >= 1
            ):


                self._merge_range(
                    sheet,
                    inicio,
                    ultima_row,
                    col_offset,
                )


    def _merge_range(
        self,
        sheet,
        start_row,
        end_row,
        column,
    ):


        sheet.merge_cells(
            start_row=start_row,
            start_column=column,
            end_row=end_row,
            end_column=column,
        )


    # ==================================================
    # ENTRADAS DE UM PROFESSOR EM UM SLOT
    # ==================================================


    def _entradas_professor_slot(
        self,
        grid,
        professor,
        dia,
        aula,
    ):


        entradas = []


        is_planning = False


        bloco_encontrado = None


        for turma in (
            grid.turmas()
        ):


            cell = grid.get(
                turma,
                dia,
                aula,
            )


            if (
                not cell
                or cell.professor
                != professor
            ):
                continue


            bloco_encontrado = (
                cell.bloco_id
            )


            # ------------------------------------------
            # PLANEJAMENTO COLETIVO
            # ------------------------------------------


            if (
                cell.bloco_id
                == "PLANEJAMENTO"
            ):


                entradas.append(
                    cell.texto
                )


                is_planning = True


            # ------------------------------------------
            # ENTRADAS VIRTUAIS
            # ------------------------------------------
            #
            # São impressas sem o nome/ID
            # da turma virtual.
            # ------------------------------------------


            elif cell.bloco_id in [
                "PROJETO",
                "ATIVIDADE",
                "MAGNETICA",
                "A_DEFINIR",
                "INDISPONIVEL",
            ]:


                entradas.append(
                    cell.texto
                )


            # ------------------------------------------
            # AULAS REAIS
            # ------------------------------------------


            else:


                entradas.append(
                    f"{turma} - "
                    f"{cell.texto}"
                )


        return (
            entradas,
            is_planning,
            bloco_encontrado,
        )


    # ==================================================
    # PROFESSORES DO GRID
    # ==================================================


    def _professores_do_grid(
        self,
        grid,
    ):


        professores = set()


        for turma in (
            grid.turmas()
        ):


            for dia in (
                self._dias()
            ):


                for aula in (
                    self._aulas()
                ):


                    cell = grid.get(
                        turma,
                        dia,
                        aula,
                    )


                    if (
                        cell
                        and cell.professor
                    ):


                        professores.add(
                            cell.professor
                        )


        return sorted(
            professores
        )


    # ==================================================
    # CONFIGURAÇÃO GERAL
    # ==================================================


    def _setup_general_sheet(
        self,
        sheet,
    ):


        sheet.sheet_view.showGridLines = (
            False
        )


        sheet.column_dimensions[
            "A"
        ].width = 10


        dias = self._dias()


        for col in range(
            2,
            len(dias) + 2,
        ):


            from openpyxl.utils import (
                get_column_letter,
            )


            letter = (
                get_column_letter(
                    col
                )
            )


            sheet.column_dimensions[
                letter
            ].width = 25


    # ==================================================
    # DADOS AUXILIARES
    # ==================================================


    def _turmas_ativas(
        self,
    ):


        return [
            turma
            for turma
            in self.base.turmas
            if turma.ativa
        ]


    def _dias(
        self,
    ):


        dias = []


        for slot in (
            self.base.slots
        ):


            if (
                slot.dia
                not in dias
            ):


                dias.append(
                    slot.dia
                )


        return dias


    def _aulas(
        self,
    ):


        return sorted(
            {
                slot.aula
                for slot
                in self.base.slots
            }
        )


    def _criar_mapa_componente_grupo(
        self,
    ):


        mapa = {}


        for esp in (
            self.base.especialidades
        ):


            mapa[
                esp.sigla.upper()
            ] = (
                esp.componente.upper()
            )


        return mapa


    def _criar_mapa_professores_por_area(
        self,
    ):


        mapa = {}


        for atribuicao in (
            self.base.atribuicoes
        ):


            if not (
                atribuicao.professor
            ):
                continue


            sigla = (
                atribuicao
                .especialidade
                .upper()
            )


            area = (
                self
                .componente_para_grupo
                .get(
                    sigla
                )
            )


            if area:


                if (
                    area
                    not in mapa
                ):


                    mapa[
                        area
                    ] = set()


                mapa[
                    area
                ].add(
                    atribuicao.professor
                )


        return {
            area: list(
                profs
            )
            for (
                area,
                profs,
            )
            in mapa.items()
        }


    # ==================================================
    # ABA DE REUNIÕES COLETIVAS
    # ==================================================


    def _write_reunioes_sheet(
        self,
        sheet,
        grid,
    ):
        """
        Constrói quadro geral dos grupos de
        planejamento/reuniões coletivas por slot.
        """


        dias = self._dias()
        aulas = self._aulas()


        self._setup_general_sheet(
            sheet
        )


        start_row = 1


        total_colunas = (
            len(dias) + 1
        )


        sheet.merge_cells(
            start_row=start_row,
            start_column=1,
            end_row=start_row,
            end_column=total_colunas,
        )


        title_cell = sheet.cell(
            row=start_row,
            column=1,
            value=(
                "QUADRO GERAL DE PLANEJAMENTOS "
                "/ REUNIÕES COLETIVAS"
            ),
        )


        ExcelStyles.apply_title(
            title_cell
        )


        sheet.row_dimensions[
            start_row
        ].height = 30


        header_row = (
            start_row + 1
        )


        self._write_header(
            sheet=sheet,
            dias=dias,
            row=header_row,
        )


        body_start = (
            start_row + 2
        )


        siglas_conhecidas = [
            "LEST",
            "CNST",
            "CHSA",
            "FTP",
            "MEST",
            "ART",
            "POR",
            "EDF",
            "ING",
        ]


        for (
            row_offset,
            aula,
        ) in enumerate(
            aulas
        ):


            row = (
                body_start
                + row_offset
            )


            aula_cell = sheet.cell(
                row=row,
                column=1,
                value=aula,
            )


            ExcelStyles.apply_aula_cell(
                aula_cell
            )


            max_grupos_neste_horario = 1


            for (
                col_offset,
                dia,
            ) in enumerate(
                dias,
                start=2,
            ):


                grupos_em_reuniao = []


                grupo_estilo = (
                    "PLANEJAMENTO"
                )


                for turma in (
                    grid.turmas()
                ):


                    cell = grid.get(
                        turma,
                        dia,
                        aula,
                    )


                    if not (
                        cell
                        and cell.bloco_id
                        == "PLANEJAMENTO"
                        and cell.texto
                    ):
                        continue


                    texto_original = (
                        cell.texto.strip()
                    )


                    if (
                        texto_original
                        not in grupos_em_reuniao
                    ):


                        grupos_em_reuniao.append(
                            texto_original
                        )


                    texto_upper = (
                        texto_original.upper()
                    )


                    sigla_encontrada = None


                    for sigla in (
                        siglas_conhecidas
                    ):


                        if (
                            sigla
                            in texto_upper
                        ):


                            sigla_encontrada = (
                                sigla
                            )


                            break


                    if sigla_encontrada:


                        grupo_estilo = (
                            self
                            .componente_para_grupo
                            .get(
                                sigla_encontrada,
                                sigla_encontrada,
                            )
                        )


                    else:


                        grupo_estilo = (
                            self
                            .componente_para_grupo
                            .get(
                                texto_upper,
                                "PLANEJAMENTO",
                            )
                        )


                if grupos_em_reuniao:


                    texto = "\n".join(
                        sorted(
                            grupos_em_reuniao
                        )
                    )


                    max_grupos_neste_horario = max(
                        max_grupos_neste_horario,
                        len(
                            grupos_em_reuniao
                        ),
                    )


                else:


                    texto = ""


                cell_excel = sheet.cell(
                    row=row,
                    column=col_offset,
                    value=texto,
                )


                ExcelStyles.apply_body(
                    cell_excel,
                    texto,
                    grupo_estilo,
                )


            sheet.row_dimensions[
                row
            ].height = max(
                45,
                max_grupos_neste_horario
                * 20,
            )


    # ==================================================
    # ABA MAGNETO
    # ==================================================


    def _write_magneto_sheet(
        self,
        sheet,
        grid,
    ):
        """
        Constrói uma grade consolidada para cada
        atividade magnética materializada no Grid.

        Para cada atividade, cada célula apresenta:

        quantidade de professores encontrados
        / total de professores do campo

        seguida pelos nomes dos professores
        que o Solver colocou naquele slot.

        Exemplo:

        5/6
        CLOVIS
        FRANCISCA
        LUIZ EDUARDO
        NATALIA MASSONETTO
        VICTOR QUEIROZ
        """


        dias = self._dias()
        aulas = self._aulas()


        self._setup_general_sheet(
            sheet
        )


        # ==================================================
        # LARGURA ESPECIAL DA ABA
        # ==================================================


        from openpyxl.utils import (
            get_column_letter,
        )


        for col in range(
            2,
            len(dias) + 2,
        ):


            letter = (
                get_column_letter(
                    col
                )
            )


            sheet.column_dimensions[
                letter
            ].width = 32


        # ==================================================
        # CONSTRUÇÃO DO MAPA DAS ATIVIDADES
        # ==================================================
        #
        # Estrutura:
        #
        # {
        #     "ARTIC PLAN 1 ANO": {
        #
        #         "professores": {
        #             "NATHALIA LUIZA",
        #             ...
        #         },
        #
        #         "slots": {
        #
        #             ("SEG", 1): {
        #                 "NATHALIA LUIZA",
        #                 ...
        #             },
        #
        #             ...
        #         }
        #     }
        # }
        # ==================================================


        atividades = {}


        for turma in (
            grid.turmas()
        ):


            for dia in (
                dias
            ):


                for aula in (
                    aulas
                ):


                    cell = grid.get(
                        turma,
                        dia,
                        aula,
                    )


                    if not cell:
                        continue


                    if (
                        cell.bloco_id
                        != "MAGNETICA"
                    ):
                        continue


                    atividade = str(
                        cell.texto
                    ).strip()


                    professor = str(
                        cell.professor
                    ).strip()


                    if not atividade:
                        continue


                    if (
                        atividade
                        not in atividades
                    ):


                        atividades[
                            atividade
                        ] = {
                            "professores": set(),
                            "slots": {},
                        }


                    if professor:


                        atividades[
                            atividade
                        ][
                            "professores"
                        ].add(
                            professor
                        )


                    chave_slot = (
                        dia,
                        aula,
                    )


                    atividades[
                        atividade
                    ][
                        "slots"
                    ].setdefault(
                        chave_slot,
                        set(),
                    )


                    if professor:


                        atividades[
                            atividade
                        ][
                            "slots"
                        ][
                            chave_slot
                        ].add(
                            professor
                        )


        # ==================================================
        # CASO NÃO HAJA ATIVIDADES MAGNÉTICAS
        # ==================================================


        if not atividades:


            sheet.merge_cells(
                start_row=1,
                start_column=1,
                end_row=1,
                end_column=(
                    len(dias)
                    + 1
                ),
            )


            cell = sheet.cell(
                row=1,
                column=1,
                value=(
                    "NENHUMA ATIVIDADE "
                    "MAGNÉTICA MATERIALIZADA"
                ),
            )


            ExcelStyles.apply_title(
                cell
            )


            return


        # ==================================================
        # ESCREVE AS GRADES
        # ==================================================


        current_row = 1


        total_colunas = (
            len(dias) + 1
        )


        for atividade in sorted(
            atividades
        ):


            dados = (
                atividades[
                    atividade
                ]
            )


            professores = sorted(
                dados[
                    "professores"
                ]
            )


            total_professores = len(
                professores
            )


            # ==============================================
            # TÍTULO
            # ==============================================


            sheet.merge_cells(
                start_row=current_row,
                start_column=1,
                end_row=current_row,
                end_column=total_colunas,
            )


            title_cell = sheet.cell(
                row=current_row,
                column=1,
                value=atividade,
            )


            ExcelStyles.apply_title(
                title_cell
            )


            sheet.row_dimensions[
                current_row
            ].height = 28


            # ==============================================
            # RESUMO DO CAMPO
            # ==============================================


            resumo_row = (
                current_row + 1
            )


            sheet.merge_cells(
                start_row=resumo_row,
                start_column=1,
                end_row=resumo_row,
                end_column=total_colunas,
            )


            resumo_texto = (
                f"Professores do campo: "
                f"{total_professores}\n"
                + ", ".join(
                    professores
                )
            )


            resumo_cell = sheet.cell(
                row=resumo_row,
                column=1,
                value=resumo_texto,
            )


            ExcelStyles.apply_body(
                resumo_cell,
                resumo_texto,
                "ATIVIDADE",
            )


            sheet.row_dimensions[
                resumo_row
            ].height = 45


            # ==============================================
            # CABEÇALHO
            # ==============================================


            header_row = (
                current_row + 2
            )


            self._write_header(
                sheet=sheet,
                dias=dias,
                row=header_row,
            )


            # ==============================================
            # CORPO DA GRADE
            # ==============================================


            body_start = (
                current_row + 3
            )


            for (
                row_offset,
                aula,
            ) in enumerate(
                aulas
            ):


                row = (
                    body_start
                    + row_offset
                )


                aula_cell = sheet.cell(
                    row=row,
                    column=1,
                    value=aula,
                )


                ExcelStyles.apply_aula_cell(
                    aula_cell
                )


                altura_max = 45


                for (
                    col_offset,
                    dia,
                ) in enumerate(
                    dias,
                    start=2,
                ):


                    professores_slot = sorted(
                        dados[
                            "slots"
                        ].get(
                            (
                                dia,
                                aula,
                            ),
                            set(),
                        )
                    )


                    quantidade = len(
                        professores_slot
                    )


                    if (
                        quantidade
                        > 0
                    ):


                        texto = (
                            f"{quantidade}/"
                            f"{total_professores}"
                        )


                        texto += (
                            "\n"
                            + "\n".join(
                                professores_slot
                            )
                        )


                    else:


                        texto = ""


                    cell_excel = sheet.cell(
                        row=row,
                        column=col_offset,
                        value=texto,
                    )


                    ExcelStyles.apply_body(
                        cell_excel,
                        texto,
                        "ATIVIDADE",
                    )


                    if (
                        quantidade
                        > 0
                    ):


                        altura_max = max(
                            altura_max,
                            25
                            + (
                                quantidade
                                * 18
                            ),
                        )


                sheet.row_dimensions[
                    row
                ].height = (
                    altura_max
                )


            # ==============================================
            # ESPAÇO PARA PRÓXIMA ATIVIDADE
            # ==============================================


            current_row = (
                body_start
                + len(aulas)
                + 2
            )