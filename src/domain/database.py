from dataclasses import dataclass, field

from src.domain.models import (
    Curso,
    Turma,
    Professor,
    Especialidade,
    ParPedagogico,
    PadraoPedagogico,
    Atribuicao,
    BlocoPedagogico,
    Slot,
    Restricao,
    AreaCurso,
    AfinidadeArea,
    Peso,
    Planejamento,
    AtividadeAvulsa,
    AtividadeMagnetica,
)


@dataclass
class BaseDados:
    config: dict

    cursos: list[Curso]
    turmas: list[Turma]
    especialidades: list[Especialidade]
    pares_pedagogicos: list[ParPedagogico]
    padroes_pedagogicos: list[PadraoPedagogico]
    restricoes: list[Restricao]
    atribuicoes: list[Atribuicao]
    slots: list[Slot]

    professores: list[Professor] = None
    pesos: list[Peso] = None
    areas: list[AreaCurso] = None
    afinidade_areas: list[AfinidadeArea] = None
    blocos: list[BlocoPedagogico] | None = None

    # Disponibilidade docente.
    disponibilidade: dict | None = None

    # Planejamentos coletivos.
    planejamentos: list[Planejamento] = field(
        default_factory=list
    )

    # Atividades avulsas fixas e livres.
    atividades_avulsas: list[AtividadeAvulsa] = field(
        default_factory=list
    )

    # Atividades magnéticas.
    #
    # Na V1:
    # polaridade = 1 -> atração
    # polaridade = 0 -> reservada para implementação futura
    atividades_magneticas: list[AtividadeMagnetica] = field(
        default_factory=list
    )