import argparse
import logging
import threading
import time
from collections import defaultdict
from datetime import datetime

from ortools.sat.python import cp_model
from tqdm import tqdm

from src.data.loader import ExcelLoader
from src.data.validators import BaseDadosValidator
from src.data.analyzer import PedagogicalPairsAnalyzer
from src.builder.pedagogical_blocks import PedagogicalBlockBuilder

from src.solver.variables import DecisionVariableBuilder
from src.solver.solution_hint import SolutionHintManager

from src.solver.rules.parser import RuleParser
from src.solver.rules.engine import RuleEngine

from src.solver.constraints.block_assignment_constraint import (
    BlockAssignmentConstraint,
)
from src.solver.constraints.class_conflict_constraint import (
    TurmaConflictConstraint,
)
from src.solver.constraints.professor_conflict_constraint import (
    ProfessorConflictConstraint,
)
from src.solver.constraints.teacher_availability_constraint import (
    TeacherAvailabilityConstraint,
)
from src.solver.constraints.pedagogical_pairs_constraint import (
    PedagogicalPairsConstraint,
)
from src.solver.constraints.planejamento_constraint import (
    PlanejamentoConstraint,
)
from src.solver.constraints.atividades_avulsas_constraint import (
    AtividadesAvulsasConstraint,
)
from src.solver.constraints.atividades_magneticas_constraint import (
 AtividadesMagneticasConstraint,
)
from src.solver.constraints.max_dias_constraint import (
    MaxDiasConstraint,
)
from src.solver.constraints.carga_horaria_constraint import (
    CargaHorariaConstraint,
)

from src.solver.scheduler import Scheduler

from src.scheduling.schedule_builder import ScheduleBuilder
from src.scheduling.grid_builder import GridBuilder
from src.scheduling.grid_printer import GridPrinter
from src.scheduling.pedagogical_reporter import (
    PedagogicalPairsReporter,
)
from src.scheduling.area_grouping_reporter import (
    AreaGroupingReporter,
)

from src.export.excel_exporter import ExcelExporter

from src.solver.objectives.objective_builder import ObjectiveBuilder
from src.solver.objectives.area_compactness_objective import (
    AreaCompactnessObjective,
)
from src.solver.objectives.teacher_compactness_objective import (
    TeacherCompactnessObjective,
)
from src.solver.objectives.magnetic_activity_objective import (
    MagneticActivityObjective,
)


from src.solver.diagnostics.preflight_validator import (
    PreflightValidator,
)
from src.solver.diagnostics.planning_diagnostics import (
    PlanningDiagnostics,
)
from src.solver.diagnostics.planning_mapper import (
    PlanningMapper,
)


# ==========================================================
# PAINEL DE CAMADAS
# ==========================================================

CAMADAS = {

    # Diagnóstico
    "PREFLIGHT": True,
    "DIAG_DIAS_TRAVADOS": False,
    "DIAG_PLANEJAMENTO": False,
    "MAPA_PLANEJAMENTO": False,
    "DIAG_DIAS_USADOS": False,

    # Restrições rígidas
    "RULE_ENGINE": True,
    "CONFLITO_TURMA": True,
    "CONFLITO_PROFESSOR": True,
    "PARES_PEDAGOGICOS": True,
    "DISPONIBILIDADE": True,
    "PLANEJAMENTO_COLETIVO": True,
    "ATIVIDADES_AVULSAS": True,
    "ATIVIDADES_MAGNETICAS": True,

    # Fechamento flexível da CH
    "CARGA_HORARIA": True,

    # Max Dias
    "MAX_DIAS": True,
    "MAX_DIAS_FLEXIVEL": False,

    # Objetivos
    "OBJ_COMPACTACAO_AREAS": True,
    "OBJ_COMPACTACAO_PROFESSORES": True,
    "OBJ_MAGNETISMO": True,

    # Solution Hint
    "SOLUTION_HINT": True,
}


# None = usa o tempo da planilha.
# Exemplo: 600 para testes de 10 minutos.
TEMPO_MAX_TESTE = 300


# Caminho do Solution Hint persistente.
CAMINHO_SOLUTION_HINT = (
    "outputs/solver_hint.json"
)


# Peso de cada dia acima do Max Dias.
# Só é utilizado quando MAX_DIAS_FLEXIVEL = True.
PESO_EXCESSO_DIAS = 10000


# Incentivo para colocar A DEFINIR na grade
# até o teto calculado pela CargaHorariaConstraint.
PESO_A_DEFINIR = 200


logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s: %(message)s",
)


def ativa(nome):
    return CAMADAS.get(
        nome,
        False,
    )


def log_camadas():

    logging.info("=" * 60)
    logging.info("🎛️ CAMADAS DO MODELO")
    logging.info("=" * 60)

    for nome, ligada in CAMADAS.items():

        logging.info(
            f" {'🟢 ON ' if ligada else '🔴 OFF'} "
            f"{nome}"
        )

    if TEMPO_MAX_TESTE:

        logging.info(
            f" ⏱️ Tempo máximo de teste: "
            f"{TEMPO_MAX_TESTE}s"
        )

    if ativa(
        "SOLUTION_HINT"
    ):

        logging.info(
            f" 💡 Solution Hint: "
            f"{CAMINHO_SOLUTION_HINT}"
        )

    logging.info("=" * 60)


# ==========================================================
# DIAGNÓSTICOS
# ==========================================================

def mapear_dias_pa_pv(base):

    try:

        return MaxDiasConstraint(
            None,
            {},
            base,
            reuniao_vars={},
            a_definir_vars={},
            atividade_ocupacao_vars={},
        )._mapear_fantasmas()

    except Exception:

        logging.exception(
            "❌ Não foi possível mapear "
            "os dias de PA/PV."
        )

        return None


def diagnosticar_dias_travados(base):

    logging.info("=" * 60)

    logging.info(
        "📆 DIAS TRAVADOS POR PA/PV x MAX DIAS"
    )

    logging.info("=" * 60)

    fantasmas = mapear_dias_pa_pv(
        base
    )

    if fantasmas is None:
        return

    logging.info(
        f" Professores com PA/PV mapeado: "
        f"{len(fantasmas)}"
    )

    criticos = 0

    for prof in base.professores:

        nome = (
            str(
                prof.nome
            )
            .strip()
            .upper()
        )

        travados = fantasmas.get(
            nome,
            set(),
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

        livres = (
            max_dias
            - len(
                travados
            )
        )

        if livres <= 1:

            criticos += 1

            logging.warning(
                f" ⚠️ {nome}, "
                f"Max Dias: {max_dias}, "
                f"Travados por PA/PV/avulsas fixas: "
                f"{sorted(travados)}, "
                f"Livres p/ aulas e reuniões: "
                f"{livres}"
            )

    if criticos:

        logging.warning(
            f" Professores com 1 dia livre "
            f"ou menos: {criticos}"
        )

    else:

        logging.info(
            " ✅ Nenhum professor "
            "com dias críticos."
        )

    logging.info("=" * 60)


def diagnosticar_dias_usados(
    base,
    grid,
    solver,
    reuniao_vars,
):

    logging.info("=" * 60)

    logging.info(
        "📆 DIAS USADOS x MAX DIAS "
        "(grade final do professor)"
    )

    logging.info("=" * 60)

    dias_aulas = defaultdict(
        set
    )

    dias_reunioes = defaultdict(
        set
    )

    dias_fixos = defaultdict(
        set
    )

    # ==================================================
    # 1. OCUPAÇÕES DO HORÁRIO GERADO
    # ==================================================

    for turma in base.turmas:

        codigo = turma.codigo

        for slot in base.slots:

            try:

                cell = grid.get(
                    codigo,
                    slot.dia,
                    slot.aula,
                )

            except Exception:

                cell = None

            professor = (
                getattr(
                    cell,
                    "professor",
                    None,
                )
                if cell
                else None
            )

            if professor:

                dias_aulas[
                    str(
                        professor
                    )
                    .strip()
                    .upper()
                ].add(
                    str(
                        slot.dia
                    )
                    .strip()
                    .upper()
                )

    # ==================================================
    # 2. REUNIÕES COLETIVAS
    # ==================================================

    if reuniao_vars:

        diag = PlanningDiagnostics(
            base
        )

        planos = {
            p.nome: p
            for p in (
                getattr(
                    base,
                    "planejamentos",
                    [],
                )
                or []
            )
        }

        for nome, slots in (
            reuniao_vars.items()
        ):

            dias_ativos = {
                slot_id
                .split("_")[0]
                .strip()
                .upper()

                for slot_id, var
                in slots.items()

                if solver.Value(
                    var
                ) == 1
            }

            plan = planos.get(
                nome
            )

            if not plan:
                continue

            for prof in (
                diag._participantes(
                    plan
                )
            ):

                dias_reunioes[
                    prof
                ] |= dias_ativos

    # ==================================================
    # 3. PA/PV E ATIVIDADES AVULSAS FIXAS
    # ==================================================

    fantasmas = (
        mapear_dias_pa_pv(
            base
        )
        or {}
    )

    for prof, dias in (
        fantasmas.items()
    ):

        dias_fixos[
            str(
                prof
            )
            .strip()
            .upper()
        ] |= {
            str(
                d
            )
            .strip()
            .upper()

            for d in dias
        }

    # ==================================================
    # 4. COMPARAÇÃO COM MAX DIAS
    # ==================================================

    limites = {}

    for p in base.professores:

        try:

            limites[
                str(
                    p.nome
                )
                .strip()
                .upper()
            ] = int(
                float(
                    p.max_dias
                )
            )

        except (
            TypeError,
            ValueError,
        ):
            continue

    estouros = 0

    for prof in sorted(
        limites
    ):

        limite = limites[
            prof
        ]

        aulas = dias_aulas.get(
            prof,
            set(),
        )

        reunioes = dias_reunioes.get(
            prof,
            set(),
        )

        fixos = dias_fixos.get(
            prof,
            set(),
        )

        total = (
            aulas
            | reunioes
            | fixos
        )

        if len(
            total
        ) > limite:

            estouros += 1

            logging.warning(
                f" ⚠️ {prof}, "
                f"Max Dias: {limite}, "
                f"Usados: {len(total)} "
                f"{sorted(total)}, "
                f"Aulas: {sorted(aulas)}, "
                f"Reuniões: {sorted(reunioes)}, "
                f"Fixos: {sorted(fixos)}"
            )

    if estouros:

        logging.warning(
            f" Professores acima do Max Dias: "
            f"{estouros} de {len(limites)}"
        )

    else:

        logging.info(
            " ✅ Nenhum professor passou "
            "do Max Dias nesta solução."
        )

    logging.info("=" * 60)


# ==========================================================
# MAIN
# ==========================================================

def main(
    input_excel: str,
    target_turma: str,
):

    logging.info(
        "===== INICIANDO GERADOR DE HORÁRIOS ====="
    )

    log_camadas()

    # ==================================================
    # 1. CARREGAMENTO
    # ==================================================

    loader = ExcelLoader(
        input_excel
    )

    base = loader.load()

    loader.load_disponibilidade(
        base,
        input_excel,
    )

    BaseDadosValidator(
        base
    ).validate()

    # ==================================================
    # 2. PREFLIGHT
    # ==================================================

    if ativa(
        "PREFLIGHT"
    ):

        preflight = PreflightValidator(
            base=base
        )

        problemas = (
            preflight.validate()
        )

        preflight.log_report()

        if problemas:

            logging.error(
                "❌ Pré-validação falhou. "
                "O solver não será executado."
            )

            return

    analise_atribuicao = (
        PedagogicalPairsAnalyzer(
            base
        ).analisar()
    )

    if ativa(
        "DIAG_DIAS_TRAVADOS"
    ):

        diagnosticar_dias_travados(
            base
        )

    # ==================================================
    # 3. CONSTRUÇÃO DOS BLOCOS
    # ==================================================

    base.blocos = (
        PedagogicalBlockBuilder(
            base
        ).build()
    )

    # ==================================================
    # MAPEAMENTO DOS PLANEJAMENTOS COLETIVOS
    # ==================================================

    if ativa(
        "MAPA_PLANEJAMENTO"
    ):

        reunioes_cabem = (
            PlanningMapper(
                base
            ).run()
        )

        if (
            not reunioes_cabem
            and ativa(
                "PLANEJAMENTO_COLETIVO"
            )
        ):

            logging.error(
                "❌ As reuniões não cabem "
                "nem sozinhas. "
                "O solver principal "
                "não será executado."
            )

            return

    # ==================================================
    # DIAGNÓSTICO DE PLANEJAMENTO COLETIVO
    # ==================================================

    if ativa(
        "DIAG_PLANEJAMENTO"
    ):

        impossiveis = (
            PlanningDiagnostics(
                base
            ).log_pre_solver()
        )

        if (
            impossiveis
            and ativa(
                "PLANEJAMENTO_COLETIVO"
            )
        ):

            logging.error(
                "❌ Planejamento impossível. "
                "O solver não será executado."
            )

            return

    # ==================================================
    # REGRAS PARAMETRIZADAS
    # ==================================================

    regras = RuleParser().parse(
        base.restricoes,
        base.padroes_pedagogicos,
    )

    # ==================================================
    # DIAGNÓSTICO TEMPORÁRIO
    # REGRAS MEST
    # ==================================================

    print()

    print(
        "===== REGRAS MEST ====="
    )

    regras_mest = 0

    for regra in regras:

        if (
            str(
                regra.alvo
            )
            .strip()
            .upper()
            == "MEST"
        ):

            regras_mest += 1

            print(
                f"ALVO={regra.alvo} "
                f"TIPO={regra.tipo} "
                f"VALOR={regra.valor} "
                f"ORIGEM={regra.regra_original}"
            )

    if regras_mest == 0:

        print(
            "Nenhuma regra MEST "
            "chegou ao RuleParser."
        )

    print(
        "======================="
    )

    print()

    # ==================================================
    # VARIÁVEIS
    # ==================================================

    model, variables = (
        DecisionVariableBuilder(
            base
        ).build()
    )

    # ==================================================
    # 4. RESTRIÇÕES RÍGIDAS
    # ==================================================

    BlockAssignmentConstraint(
        model,
        variables,
    ).build()

    if ativa(
        "RULE_ENGINE"
    ):

        RuleEngine(
            model=model,
            variables=variables,
            base=base,
            regras=regras,
        ).build()

    if ativa(
        "CONFLITO_TURMA"
    ):

        TurmaConflictConstraint(
            model,
            variables,
            base,
        ).build()

    if ativa(
        "CONFLITO_PROFESSOR"
    ):

        ProfessorConflictConstraint(
            model,
            variables,
            base,
        ).build()

    if ativa(
        "PARES_PEDAGOGICOS"
    ):

        PedagogicalPairsConstraint(
            model,
            variables,
            base,
        ).build()

    # ==================================================
    # VARIÁVEIS AUXILIARES
    # ==================================================

    reuniao_vars = {}

    atividade_vars = {}
    atividade_info = {}
    atividade_ocupacao_vars = {}

    magnetica_vars = {}
    magnetica_info = {}
    magnetica_ocupacao_vars = {}
    grupos_magneticos = {}

    a_definir_vars = {}

    # ==================================================
    # PLANEJAMENTO COLETIVO
    # ==================================================

    if ativa(
        "PLANEJAMENTO_COLETIVO"
    ):

        plan_constraint = (
            PlanejamentoConstraint(
                model,
                variables,
                base,
                analise_atribuicao,
            )
        )

        plan_constraint.build()

        reuniao_vars = (
            plan_constraint.reuniao_vars
        )

    # ==================================================
    # ATIVIDADES AVULSAS
    # ==================================================
    #
    # IMPORTANTE:
    #
    # A constraint precisa ser executada DEPOIS do
    # planejamento coletivo porque atividade livre
    # precisa enxergar reuniao_vars.
    #
    # Ela produz:
    #
    # atividade_vars
    # atividade_info
    # atividade_ocupacao_vars
    #
    # que serão reutilizados pela CH, Max Dias e Grid.
    # ==================================================

    atividades_avulsas_constraint = None

    if ativa(
        "ATIVIDADES_AVULSAS"
    ):

        atividades_avulsas_constraint = (
            AtividadesAvulsasConstraint(
                model=model,
                variables=variables,
                base=base,
                reuniao_vars=reuniao_vars,
            )
        )

        atividades_avulsas_constraint.build()

        atividade_vars = (
            atividades_avulsas_constraint
            .atividade_vars
        )

        atividade_info = (
            atividades_avulsas_constraint
            .atividade_info
        )

        atividade_ocupacao_vars = (
            atividades_avulsas_constraint
            .atividade_ocupacao_vars
        )

        logging.info(
            f"🧩 Integração de atividades avulsas: "
            f"{len(atividade_vars)} atividade(s) "
            f"livre(s) com variáveis."
        )

        # ==================================================
        # ATIVIDADES MAGNÉTICAS
        # ==================================================
        #
        # Nesta etapa criamos apenas as ocupações rígidas
        # das atividades magnéticas.
        #
        # V1:
        #
        # - somente polaridade 1;
        # - cada registro cria uma BoolVar por slot;
        # - exatamente "Aulas" períodos são escolhidos;
        # - os períodos não precisam ser consecutivos;
        # - ainda NÃO existe prêmio de atração.
        #
        # A constraint precisa conhecer:
        #
        # - aulas;
        # - planejamento coletivo;
        # - atividades avulsas fixas;
        # - atividades avulsas livres;
        # - PA/PV;
        # - indisponibilidade.
        #
        # Ela produz:
        #
        # magnetica_vars
        # magnetica_info
        # magnetica_ocupacao_vars
        # grupos_magneticos
        #
        # Essas estruturas serão reutilizadas por:
        #
        # - CargaHorariaConstraint;
        # - MaxDiasConstraint;
        # - objetivo magnético;
        # - GridBuilder.
        # ==================================================


        atividades_magneticas_constraint = None


        if ativa(
        "ATIVIDADES_MAGNETICAS"
        ):

            atividades_magneticas_constraint = (
            AtividadesMagneticasConstraint(
            model=model,
            variables=variables,
            base=base,
            reuniao_vars=reuniao_vars,
            atividade_ocupacao_vars=(
            atividade_ocupacao_vars
            ),
            )
            )


        atividades_magneticas_constraint.build()


        magnetica_vars = (
        atividades_magneticas_constraint
        .magnetica_vars
        )


        magnetica_info = (
        atividades_magneticas_constraint
        .magnetica_info
        )


        magnetica_ocupacao_vars = (
        atividades_magneticas_constraint
        .magnetica_ocupacao_vars
        )


        grupos_magneticos = (
        atividades_magneticas_constraint
        .grupos_magneticos
        )


        logging.info(
        f"🧲 Integração magnética: "
        f"{len(magnetica_vars)} atividade(s) "
        f"com variáveis."
        )

    # ==================================================
    # DISPONIBILIDADE
    # ==================================================

    if ativa(
        "DISPONIBILIDADE"
    ):

        TeacherAvailabilityConstraint(
            model,
            variables,
            base,
        ).build()

    # ==================================================
    # CARGA HORÁRIA
    # ==================================================

    carga_horaria_constraint = None

    if ativa(
        "CARGA_HORARIA"
    ):

        carga_horaria_constraint = (
            CargaHorariaConstraint(
                model=model,
                variables=variables,
                base=base,
                reuniao_vars=reuniao_vars,
                atividade_vars=atividade_vars,
                atividade_info=atividade_info,
                atividade_ocupacao_vars=(
                    atividade_ocupacao_vars
                ),
                magnetica_ocupacao_vars=(
                    magnetica_ocupacao_vars
                ),
            )
        )

        carga_horaria_constraint.build()

        a_definir_vars = (
            carga_horaria_constraint
            .a_definir_vars
        )

    # ==================================================
    # MAX DIAS
    # ==================================================

    max_dias_constraint = None

    if ativa(
        "MAX_DIAS"
    ):

        max_dias_constraint = (
            MaxDiasConstraint(
                model=model,
                variables=variables,
                base=base,
                reuniao_vars=reuniao_vars,
                a_definir_vars=a_definir_vars,
                atividade_ocupacao_vars=(
                    atividade_ocupacao_vars
                ),
                magnetica_ocupacao_vars=(
                    magnetica_ocupacao_vars
                ),
                flexivel=ativa(
                    "MAX_DIAS_FLEXIVEL"
                ),
            )
        )

        max_dias_constraint.build()

# ==================================================
# 5. OBJETIVOS
# ==================================================


    objective_builder = (
        ObjectiveBuilder(
            model,
            variables,
            base,
            regras,
        )
    )


    usar_objetivo = False


    # Guarda a instância para diagnóstico
    # pós-Solver do Magneto.
    magnetic_objective = None


    # ==================================================
    # OBJETIVO DE AGRUPAMENTO DE ÁREAS
    # ==================================================


    if ativa(
        "OBJ_COMPACTACAO_AREAS"
    ):


        AreaCompactnessObjective(
            model=model,
            variables=variables,
            base=base,
            regras=regras,
            objective_builder=objective_builder,
        ).build()


        usar_objetivo = True


    # ==================================================
    # OBJETIVO DE COMPACTAÇÃO DOS PROFESSORES
    # ==================================================
    #
    # Nesta etapa, mantemos exatamente a interface
    # existente deste objetivo.
    #
    # A atividade avulsa livre já respeita:
    #
    # - aulas;
    # - planejamento coletivo;
    # - disponibilidade;
    # - PA/PV;
    # - A DEFINIR;
    # - Max Dias.
    #
    # As atividades magnéticas também respeitam
    # rigidamente:
    #
    # - aulas;
    # - planejamento coletivo;
    # - disponibilidade;
    # - PA/PV;
    # - atividades avulsas;
    # - A DEFINIR;
    # - Max Dias, quando aplicável.
    #
    # A compactação docente ainda não recebe
    # diretamente as atividades magnéticas.
    # O comportamento magnético será tratado em
    # objetivo próprio.
    # ==================================================


    if ativa(
        "OBJ_COMPACTACAO_PROFESSORES"
    ):


        TeacherCompactnessObjective(
            model=model,
            variables=variables,
            base=base,
            regras=regras,
            objective_builder=objective_builder,
            reuniao_vars=reuniao_vars,
            a_definir_vars=a_definir_vars,
        ).build()


        usar_objetivo = True


    # ==================================================
    # OBJETIVO MAGNÉTICO
    # ==================================================
    #
    # V1:
    #
    # Premia coincidências entre professores
    # pertencentes à MESMA atividade magnética.
    #
    # A unidade de prêmio é o PAR:
    #
    # 2 professores juntos = 1 par
    # 3 professores juntos = 3 pares
    # 4 professores juntos = 6 pares
    # 5 professores juntos = 10 pares
    # 6 professores juntos = 15 pares
    # 7 professores juntos = 21 pares
    #
    # Cada par coincidente em determinado slot
    # recebe PESO 40.
    #
    # Portanto, muitos professores juntos criam
    # naturalmente uma recompensa maior.
    #
    # A continuidade entre períodos ainda NÃO
    # faz parte desta primeira versão.
    # ==================================================


    if (
        ativa(
            "OBJ_MAGNETISMO"
        )
        and magnetica_vars
        and grupos_magneticos
    ):


        magnetic_objective = (
            MagneticActivityObjective(
                model=model,
                objective_builder=objective_builder,
                magnetica_vars=magnetica_vars,
                magnetica_info=magnetica_info,
                grupos_magneticos=grupos_magneticos,
                peso_coincidencia=10,
                peso_continuidade=10,
            )
        )


        termos_magneticos = (
            magnetic_objective.build()
        )


        if termos_magneticos > 0:


            logging.info(
                f"🧲 Objetivo magnético ativo: "
                f"{termos_magneticos} termos "
                f"de coincidência."
            )


            usar_objetivo = True


        else:


            logging.warning(
                "⚠️ OBJ_MAGNETISMO está ligado, "
                "mas nenhum termo magnético "
                "foi criado."
            )


    elif ativa(
        "OBJ_MAGNETISMO"
    ):


        logging.warning(
            "⚠️ OBJ_MAGNETISMO está ligado, "
            "mas não há variáveis ou grupos "
            "magnéticos disponíveis."
        )


    # ==================================================
    # OBJETIVO DE A DEFINIR
    # ==================================================


    if (
        carga_horaria_constraint
        and carga_horaria_constraint
        .a_definir_total_vars
    ):


        total_termos_adef = 0


        for (
            prof,
            total_adef,
        ) in (
            carga_horaria_constraint
            .a_definir_total_vars
            .items()
        ):


            objective_builder.add_term(
                expression=total_adef,
                peso=PESO_A_DEFINIR,
                descricao=(
                    f"TOTAL A DEFINIR {prof}"
                ),
            )


            total_termos_adef += 1


        logging.info(
            f"🧩 Incentivo de A DEFINIR: "
            f"{total_termos_adef} termos agregados "
            f"(peso {PESO_A_DEFINIR})."
        )


        usar_objetivo = True


    # ==================================================
    # PENALIDADE DE EXCESSO DE DIAS
    # ==================================================


    if (
        max_dias_constraint
        and max_dias_constraint.flexivel
        and max_dias_constraint.excessos
    ):


        for (
            prof,
            info,
        ) in (
            max_dias_constraint
            .excessos
            .items()
        ):


            objective_builder.add_term(
                expression=info["var"],
                peso=-PESO_EXCESSO_DIAS,
                descricao=(
                    f"EXCESSO DIAS {prof}"
                ),
            )


        usar_objetivo = True


        logging.info(
            f"⚖️ Penalidade de excesso "
            f"de dias aplicada a "
            f"{len(max_dias_constraint.excessos)} "
            f"professores "
            f"(peso {PESO_EXCESSO_DIAS})."
        )


    # ==================================================
    # CONSTRUÇÃO FINAL DA FUNÇÃO OBJETIVO
    # ==================================================


    if usar_objetivo:


        objective_builder.build()
        objective_builder.imprimir_resumo()


    else:


        logging.info(
            "🎯 Nenhum objetivo ativo: "
            "o solver buscará apenas "
            "um horário válido."
        )
        
    # ==================================================
    # 6. SOLUTION HINT
    # ==================================================
    #
    # Continua usando somente posições dos
    # blocos de aula.
    #
    # Atividade avulsa livre ainda NÃO entra no hint.
    # ==================================================

    hint_manager = SolutionHintManager(
        CAMINHO_SOLUTION_HINT
    )

    dados_hint_anterior = {}

    if ativa(
        "SOLUTION_HINT"
    ):

        dados_hint_anterior = (
            hint_manager.carregar()
        )

        if dados_hint_anterior:

            blocos_aplicados = 0
            valores_sugeridos = 0
            ignorados = 0

            for (
                bloco_id,
                slot_salvo,
            ) in (
                dados_hint_anterior.items()
            ):

                slots_dict = (
                    variables.get(
                        bloco_id
                    )
                )

                if not slots_dict:

                    ignorados += 1
                    continue

                if (
                    slot_salvo
                    not in slots_dict
                ):

                    ignorados += 1
                    continue

                blocos_aplicados += 1

                for (
                    slot_id,
                    var,
                ) in (
                    slots_dict.items()
                ):

                    valor = (
                        1
                        if slot_id
                        == slot_salvo
                        else 0
                    )

                    model.AddHint(
                        var,
                        valor,
                    )

                    valores_sugeridos += 1

            logging.info(
                f"💡 Solution Hint aplicado: "
                f"{blocos_aplicados}/"
                f"{len(dados_hint_anterior)} blocos, "
                f"{valores_sugeridos} valores sugeridos, "
                f"{ignorados} ignorados."
            )

        else:

            logging.info(
                "💡 Esta execução será usada "
                "para criar a primeira base de hint."
            )

    else:

        logging.info(
            "💡 Solution Hint desativado."
        )

    # ==================================================
    # 7. SOLVER
    # ==================================================

    config = dict(
        getattr(
            base,
            "config",
            {},
        )
        or {}
    )

    if TEMPO_MAX_TESTE:

        config[
            "MAX_TIME_SECONDS"
        ] = TEMPO_MAX_TESTE


    scheduler = Scheduler(
        model,
        config=config,
    )

    def rodar_animacao(
        evento,
    ):

        with tqdm(
            total=0,
            desc="🧠 O Solver está pensando",
            bar_format=(
                "{desc}, "
                "⏳ Tempo decorrido: {elapsed}"
            ),
        ) as pbar:

            while not evento.is_set():

                time.sleep(
                    1
                )

                pbar.update(
                    1
                )

    parar_evento = (
        threading.Event()
    )

    t_animacao = (
        threading.Thread(
            target=rodar_animacao,
            args=(
                parar_evento,
            ),
        )
    )

    t_animacao.start()

    inicio = time.time()

    try:

        solver, status = (
            scheduler.solve()
        )

    finally:

        parar_evento.set()
        t_animacao.join()

    tempo_decorrido = (
        time.time()
        - inicio
    )

    if status not in (
        cp_model.OPTIMAL,
        cp_model.FEASIBLE,
    ):

        logging.error(
            f"Não foi possível encontrar "
            f"uma solução. STATUS: {status}"
        )

        logging.error(
            "Camadas desligadas neste teste: "
            + (
                ", ".join(
                    n
                    for n, v
                    in CAMADAS.items()
                    if not v
                )
                or "nenhuma"
            )
        )

        return

    logging.info(
        f"✅ Solução encontrada "
        f"({status}) em "
        f"{tempo_decorrido:.1f}s"
    )

    # ==================================================
    # SOLUTION HINT
    # COMPARAÇÃO E ATUALIZAÇÃO
    # ==================================================

    if ativa(
        "SOLUTION_HINT"
    ):

        if dados_hint_anterior:

            hint_manager.comparar(
                solver=solver,
                variables=variables,
                dados_hint=dados_hint_anterior,
            )

        hint_manager.salvar(
            solver=solver,
            variables=variables,
        )

    # ==================================================
    # ATIVIDADES AVULSAS LIVRES
    # DIAGNÓSTICO DA ESCOLHA
    # ==================================================

    if (
        atividade_vars
        and atividade_info
    ):

        logging.info("=" * 60)

        logging.info(
            "🧩 ATIVIDADES AVULSAS LIVRES "
            "ESCOLHIDAS PELO SOLVER"
        )

        logging.info("=" * 60)

        total_livres_escolhidas = 0

        for (
            indice,
            slots_dict,
        ) in (
            atividade_vars.items()
        ):

            info = (
                atividade_info.get(
                    indice,
                    {}
                )
            )

            if info.get(
                "fixa"
            ):
                continue

            professor = (
                info.get(
                    "professor",
                    "DESCONHECIDO",
                )
            )

            atividade = (
                info.get(
                    "atividade",
                    "ATIVIDADE",
                )
            )

            tamanho = int(
                info.get(
                    "aulas",
                    0,
                )
                or 0
            )

            escolhidos = []

            for (
                slot_id,
                var,
            ) in (
                slots_dict.items()
            ):

                if solver.Value(
                    var
                ) == 1:

                    escolhidos.append(
                        slot_id
                    )

            if len(
                escolhidos
            ) == 1:

                logging.info(
                    f"🧩 {professor}: "
                    f"'{atividade}', "
                    f"{tamanho} aula(s), "
                    f"início={escolhidos[0]}"
                )

                total_livres_escolhidas += 1

            else:

                logging.error(
                    f"❌ {professor}: "
                    f"'{atividade}' possui "
                    f"{len(escolhidos)} "
                    f"janelas escolhidas: "
                    f"{escolhidos}"
                )

        logging.info(
            f"✅ Atividades livres "
            f"escolhidas: "
            f"{total_livres_escolhidas}"
        )

        logging.info("=" * 60)

    # ==================================================
    # RESULTADO DO MAGNETO
    # ==================================================


    if magnetic_objective:


        magnetic_objective.log_resultado(
            solver
        )

    # ==================================================
    # EXCESSOS DE DIAS
    # ==================================================

    if (
        max_dias_constraint
        and max_dias_constraint.flexivel
    ):

        max_dias_constraint.log_excessos(
            solver
        )

    # ==================================================
    # PLANEJAMENTOS COLETIVOS ALOCADOS
    # ==================================================

    if (
        ativa(
            "DIAG_PLANEJAMENTO"
        )
        and reuniao_vars
    ):

        PlanningDiagnostics(
            base
        ).log_pos_solver(
            solver,
            reuniao_vars,
        )

    # ==================================================
    # 8. RELATÓRIOS E EXPORTAÇÃO
    # ==================================================

    schedule = ScheduleBuilder(
        base=base,
        variables=variables,
        solver=solver,
    ).build()

    # ==================================================
    # DIAGNÓSTICO TEMPORÁRIO DE MAT
    # ==================================================

    print(
        "\n===== BLOCOS MAT DO ADONIAS ====="
    )

    for bloco in base.blocos:

        if not bloco.id.startswith(
            (
                "1MMD01_MAT_",
                "1MMD02_MAT_",
                "1MMD03_MAT_",
                "1MMD04_MAT_",
            )
        ):
            continue

        slot_escolhido = None

        for (
            slot_id,
            var,
        ) in variables[
            bloco.id
        ].items():

            if solver.BooleanValue(
                var
            ):

                slot_escolhido = (
                    slot_id
                )

                break

        print(
            f"{bloco.id} -> "
            f"{slot_escolhido} "
            f"(tamanho={bloco.tamanho})"
        )

    print(
        "================================\n"
    )

    # ==================================================
    # GRID
    # ==================================================

    grid = GridBuilder(
        schedule,
        solver=solver,
        base=base,
        reuniao_vars=reuniao_vars,
        variables=variables,
        a_definir_vars=a_definir_vars,
        atividade_vars=atividade_vars,
        atividade_info=atividade_info,
        magnetica_vars=magnetica_vars,
        magnetica_info=magnetica_info,
    ).build()

    # ==================================================
    # RELATÓRIO DE A DEFINIR
    # ==================================================

    if (
        carga_horaria_constraint
        and a_definir_vars
    ):

        logging.info("=" * 60)

        logging.info(
            "🧩 FECHAMENTO FLEXÍVEL DE A DEFINIR"
        )

        logging.info("=" * 60)

        incompletos = 0

        for prof in sorted(
            a_definir_vars
        ):

            alvo = (
                carga_horaria_constraint
                .a_definir_alvo
                .get(
                    prof,
                    0,
                )
            )

            total_var = (
                carga_horaria_constraint
                .a_definir_total_vars
                .get(
                    prof
                )
            )

            if total_var is not None:

                alocado = solver.Value(
                    total_var
                )

            else:

                alocado = sum(
                    solver.Value(
                        var
                    )
                    for var
                    in a_definir_vars[
                        prof
                    ].values()
                )

            faltante = max(
                0,
                alvo - alocado,
            )

            if faltante > 0:

                incompletos += 1

                logging.info(
                    f"👨🏫 {prof}: "
                    f"ADEF alvo={alvo}, "
                    f"alocado={alocado}, "
                    f"fora do turno={faltante}"
                )

        if incompletos == 0:

            logging.info(
                "✅ Todos os A DEFINIR alvo "
                "couberam na grade."
            )

        else:

            logging.info(
                f"Professores com parte do "
                f"A DEFINIR fora do turno: "
                f"{incompletos}"
            )

        logging.info("=" * 60)

    # ==================================================
    # DIAGNÓSTICO DE DIAS USADOS
    # ==================================================

    if ativa(
        "DIAG_DIAS_USADOS"
    ):

        diagnosticar_dias_usados(
            base,
            grid,
            solver,
            reuniao_vars,
        )

    # ==================================================
    # RELATÓRIO DE PARES
    # ==================================================

    PedagogicalPairsReporter(
        solver=solver,
        variables=variables,
        base=base,
        analise_previa=analise_atribuicao,
    ).print_report()

    # ==================================================
    # RELATÓRIO DE AGRUPAMENTO DE ÁREAS
    # ==================================================

    area_reporter = (
        AreaGroupingReporter(
            solver=solver,
            variables=variables,
            base=base,
        )
    )

    area_reporter.print_report()

    estatisticas = (
        area_reporter.get_stats()
        if hasattr(
            area_reporter,
            "get_stats",
        )
        else {}
    )

    # ==================================================
    # AMOSTRA DE HORÁRIO
    # ==================================================

    print(
        f"\n===== AMOSTRA DE HORÁRIO: "
        f"{target_turma} ====="
    )

    GridPrinter.print_turma(
        grid,
        target_turma,
    )

    # ==================================================
    # EXPORTAÇÃO
    # ==================================================

    timestamp = (
        datetime.now()
        .strftime(
            "%Y%m%d_%H%M%S"
        )
    )

    caminho_saida = (
        f"outputs/"
        f"horario_gerado_"
        f"{timestamp}.xlsx"
    )

    try:

        ExcelExporter(
            base=base,
            solver=solver,
            tempo_decorrido=tempo_decorrido,
            analise_areas=estatisticas,
        ).export(
            grid=grid,
            caminho_saida=caminho_saida,
        )

        logging.info(
            f"✅ Arquivo Excel exportado: "
            f"{caminho_saida}"
        )

    except Exception:

        logging.exception(
            "Erro crítico ao exportar o Excel."
        )

        return

    logging.info(
        "===== PROCESSO FINALIZADO "
        "COM SUCESSO ====="
    )


if __name__ == "__main__":

    parser = (
        argparse.ArgumentParser()
    )

    parser.add_argument(
        "--input",
        type=str,
        default=(
            "excel/"
            "GERADOR_DE_HORARIOS.xlsx"
        ),
    )

    parser.add_argument(
        "--turma",
        type=str,
        default="1ADM01",
    )

    args = parser.parse_args()

    main(
        input_excel=args.input,
        target_turma=args.turma,
    )