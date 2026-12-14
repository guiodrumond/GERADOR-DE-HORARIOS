from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class Curso:
    """
    Representa um curso técnico.

    Exemplo:
    ADM, MMD, TI, IA, PUB, GSD.
    """

    nome_curso: str
    codigo: str
    especialidade_ftp: str
    padrao_ftp: str


@dataclass(frozen=True)
class Turma:
    """
    Representa uma turma ativa ou inativa do sistema.
    """

    codigo: str
    curso: str
    padrao_ftp: str
    ativa: bool
    ano: int


@dataclass(frozen=True)
class Professor:
    """
    Representa um professor e sua especialidade principal.
    """

    nome: str
    especialidade: str
    componente: str
    carga_horaria: int
    max_dias: int
    ativo: bool
    anos_atuacao: Optional[str] = None
    area: Optional[str] = None
    plan_ind: int = 0


@dataclass(frozen=True)
class Especialidade:
    """
    Representa uma especialidade/componente curricular do 1º ano.

    Exemplo:
    POR, MAT, FIS, QUI, HIS, SOC, FTP, PROJ.
    """

    id: int
    componente: str
    nome: str
    sigla: str
    aulas: int
    ano: int


@dataclass(frozen=True)
class Peso:
    """
    Representa um peso de otimização vindo da aba PESOS.
    """

    objetivo: str
    nivel: int
    peso: int


@dataclass(frozen=True)
class Restricao:
    """
    Representa uma regra parametrizada da aba RESTRICOES.
    """

    regra: str
    valor: str


@dataclass(frozen=True)
class Atribuicao:
    """
    Representa a atribuição atual de uma especialidade
    a um professor em uma turma.
    """

    turma: str
    especialidade: str
    professor: str


@dataclass(frozen=True)
class ParPedagogico:
    """
    Representa duas especialidades que precisam formar
    um bloco inseparável.
    """

    codigo: str
    ano: int
    especialidade_1: str
    especialidade_2: str


@dataclass(frozen=True)
class PadraoPedagogico:
    """
    Representa padrões pedagógicos parametrizados.

    Exemplo:
    CHSA BLOCO_OTIMO 6
    PROJ FIXO TER1-TER4
    FTP BLOCO4 S
    """

    componente: str
    tipo: str
    valor: str


@dataclass(frozen=True)
class Slot:
    """
    Representa um slot possível da semana.

    Exemplo:
    SEG aula 1, TER aula 4.
    """

    dia: str
    aula: int


@dataclass(frozen=True)
class AreaCurso:
    """
    Representa a área de negócio/pedagógica
    associada ao curso.

    Exemplo:
    TI -> Tecnologia
    ADM -> Negocios
    MMD -> Multimidia
    """

    curso: str
    area: str


@dataclass(frozen=True)
class AfinidadeArea:
    """
    Representa o custo de proximidade
    entre áreas de cursos.
    """

    area_a: str
    area_b: str
    custo: int


@dataclass(frozen=True)
class BlocoPedagogico:
    """
    Unidade básica que será posicionada pelo solver.

    Um bloco pode representar:
    - uma disciplina
    - um par pedagógico
    - FTP
    - Projetos

    O solver trabalha com blocos e não com disciplinas.
    """

    id: str
    turma: str
    componentes: list[str]
    tamanho: int
    fixo: bool = False


@dataclass(frozen=True)
class RegraParametrizada:

    alvo: str
    tipo: str
    valor: str
    regra_original: str


@dataclass(frozen=True)
class Planejamento:
    nome: str
    tamanho: int
    ano: Optional[str] = None
    area: Optional[str] = None
    componente: Optional[str] = None
    especialidade: Optional[str] = None
    grupo: Optional[str] = None


@dataclass(frozen=True)
class AtividadeAvulsa:
    """
    Atividade docente avulsa.

    Pode funcionar de duas formas:

    1. FIXA

    Dia e aula_inicial preenchidos.
    O horário é determinado pela planilha.

    2. LIVRE

    Dia e aula_inicial vazios.
    O Solver escolhe onde posicionar a atividade.

    O campo aulas representa a duração contínua
    da atividade.

    Exemplo:

        aulas=2
        dia="QUA"
        aula_inicial=3

    ocupa:

        QUA_3
        QUA_4
    """

    professor: str
    atividade: str
    aulas: int
    dia: Optional[str] = None
    aula_inicial: Optional[int] = None

    @property
    def fixa(self) -> bool:
        """
        Retorna True quando a atividade possui
        posição fixa definida na planilha.
        """

        return (
            self.dia is not None
            and self.aula_inicial is not None
        )

    @property
    def aula_final(self) -> Optional[int]:
        """
        Calcula automaticamente a aula final
        das atividades fixas.

        Mantemos esta propriedade também para
        facilitar a compatibilidade com partes
        existentes do sistema que consultam
        aula_final.
        """

        if not self.fixa:
            return None

        return (
            int(self.aula_inicial)
            + int(self.aulas)
            - 1
        )


@dataclass(frozen=True)
class AtividadeMagnetica:
    """
    Atividade docente com comportamento magnético.

    Diferentemente de AtividadeAvulsa, o campo
    'aulas' NÃO representa necessariamente um
    bloco contínuo.

    Ele representa a quantidade de períodos
    semanais que deverão ser destinados à
    atividade para aquele professor.

    Exemplo:

        professor="NATHALIA LUIZA"
        atividade="ARTIC PLAN 1 ANO"
        aulas=6
        polaridade=1

    significa que NATHALIA LUIZA deverá possuir
    6 períodos semanais de ARTIC PLAN 1 ANO.

    O Solver poderá distribuir esses períodos
    pelos slots disponíveis.

    O objetivo magnético tentará fazer esses
    períodos coincidirem com os períodos dos
    outros professores que possuam:

        mesma atividade
        mesma polaridade positiva

    V1:

        polaridade = 1
            atração magnética ativa.

        polaridade = 0
            reservada para implementação futura
            da repulsão.

    A polaridade não altera a quantidade de
    períodos obrigatórios. Ela define apenas
    o comportamento do objetivo magnético.
    """

    professor: str
    atividade: str
    aulas: int
    polaridade: int

    @property
    def atrativa(self) -> bool:
        """
        Indica se a atividade participa do
        objetivo de atração magnética.

        Na V1 somente polaridade 1 é implementada.
        """

        return int(
            self.polaridade
        ) == 1