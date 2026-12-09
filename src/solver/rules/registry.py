import logging


# ==========================================================
# HANDLERS ATIVOS
# ==========================================================

from src.solver.rules.handlers.fixed_schedule_handler import (
    FixedScheduleHandler,
)

from src.solver.rules.handlers.different_days_handler import (
    DifferentDaysHandler,
)

from src.solver.rules.handlers.max_consecutive_handler import (
    MaxConsecutiveHandler,
)

from src.solver.rules.handlers.block_continuous_handler import (
    BlockContinuousHandler,
)

from src.solver.rules.handlers.colar_duplas_handler import (
    ColarDuplasHandler,
)


class NoOpHandler:
    """
    Padrão Null Object.

    Usado para regras existentes no Excel
    que são tratadas em outras partes
    do sistema.
    """

    def __init__(
        self,
        *args,
        **kwargs,
    ):
        pass

    def apply(
        self,
        regra,
    ) -> int:

        return 0


class RuleRegistry:
    """
    Catálogo central dos tipos de regra
    suportados pelo sistema.
    """

    # ======================================================
    # REGRAS ATIVAS
    # ======================================================

    _ACTIVE_RULES = {

        "DIA":
            FixedScheduleHandler,

        "AULA_INICIAL":
            FixedScheduleHandler,

        "AULA_FINAL":
            FixedScheduleHandler,

        "DIAS_DIFERENTES":
            DifferentDaysHandler,

        "MAX_CONSECUTIVAS":
            MaxConsecutiveHandler,

        "BLOCO_CONTINUO_MINIMO":
            BlockContinuousHandler,

        # Nova regra pedagógica.
        "COLAR_DUPLAS":
            ColarDuplasHandler,
    }

    # ======================================================
    # REGRAS ESTRUTURAIS OU TRATADAS EM OUTROS LOCAIS
    # ======================================================

    _STRUCTURAL_OR_IGNORED_RULES = {

        "PARES":
            NoOpHandler,

        "BLOCO_OTIMO":
            NoOpHandler,

        "BLOCO_ACEITAVEL":
            NoOpHandler,

        "BLOCO_MINIMO":
            NoOpHandler,

        "COMPLEMENTO":
            NoOpHandler,

        "COMPLEMENTO_POSICAO":
            NoOpHandler,
    }

    # ======================================================
    # TODAS AS REGRAS
    # ======================================================

    _RULES = {
        **_ACTIVE_RULES,
        **_STRUCTURAL_OR_IGNORED_RULES,
    }

    @classmethod
    def is_supported(
        cls,
        tipo: str,
    ) -> bool:

        return (
            tipo
            in cls._RULES
        )

    @classmethod
    def get_handler(
        cls,
        tipo: str,
    ):

        if not cls.is_supported(
            tipo
        ):

            raise ValueError(
                f"Tipo de regra não suportado "
                f"pelo sistema: '{tipo}'"
            )

        handler = (
            cls._RULES[tipo]
        )

        if handler == NoOpHandler:

            logging.debug(
                f"Regra '{tipo}' identificada "
                f"como estrutural/NoOp. "
                f"Ignorando aplicação via Engine."
            )

        return handler

    @classmethod
    def supported_types(
        cls,
    ) -> list[str]:

        return sorted(
            cls._RULES.keys()
        )