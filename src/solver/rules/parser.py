from src.domain.models import RegraParametrizada


class RuleParser:

    TIPOS_VALIDOS = {
        "BLOCO_OTIMO",
        "BLOCO_ACEITAVEL",
        "BLOCO_MINIMO",
        "BLOCO_CONTINUO_MINIMO",
        "COMPLEMENTO",
        "COMPLEMENTO_POSICAO",
        "MAX_CONSECUTIVAS",
        "PARES",
        "DIAS_DIFERENTES",
        "DIA",
        "AULA_INICIAL",
        "AULA_FINAL",

        # Nova regra
        "COLAR_DUPLAS",
    }

    TIPOS_ORDENADOS = sorted(
        TIPOS_VALIDOS,
        key=len,
        reverse=True,
    )

    def parse(
        self,
        restricoes,
        padroes_pedagogicos=None,
    ):
        regras = []

        # ==================================================
        # 1. RESTRIÇÕES
        #
        # Mantém exatamente o comportamento que já existia.
        # ==================================================

        for restricao in restricoes:

            if not restricao.regra:
                continue

            regra = self._parse_regra(
                restricao.regra,
                restricao.valor,
            )

            regras.append(regra)

        # ==================================================
        # 2. PADRÕES PEDAGÓGICOS
        #
        # IMPORTANTE:
        #
        # Os padrões pedagógicos antigos continuam sendo
        # responsabilidade dos mecanismos que já existiam.
        #
        # O RuleParser NÃO vai validar nem reinterpretar
        # esses padrões.
        #
        # A única exceção nova é COLAR_DUPLAS.
        # ==================================================

        for padrao in (
            padroes_pedagogicos or []
        ):

            tipo = self._norm(
                getattr(
                    padrao,
                    "tipo",
                    None,
                )
            )

            # Ignora qualquer padrão pedagógico
            # que não seja a nova regra.
            #
            # Exemplos ignorados aqui:
            #
            # BLOCO_OTIMO
            # BLOCO_ACEITAVEL
            # BLOCO_MINIMO
            # COMPLEMENTO
            # POSICAO_COMPLEMENTO
            # MAX_POR_CONSECUTIVAS
            # DUPLAS
            # DIAS_DIFERENTES
            # FIXO
            # BLOCO4
            # PADRAO_2+2
            #
            # Nada muda no tratamento anterior deles.

            if tipo != "COLAR_DUPLAS":
                continue

            componente = self._norm(
                getattr(
                    padrao,
                    "componente",
                    None,
                )
            )

            valor = getattr(
                padrao,
                "valor",
                None,
            )

            if not componente:
                continue

            regras.append(
                RegraParametrizada(
                    alvo=componente,
                    tipo="COLAR_DUPLAS",
                    valor=valor,
                    regra_original=(
                        f"{componente}_COLAR_DUPLAS"
                    ),
                )
            )

        return regras

    # ==================================================
    # RESTRIÇÕES TRADICIONAIS
    # ==================================================

    def _parse_regra(
        self,
        nome_regra: str,
        valor,
    ):

        alvo, tipo = (
            self._quebrar_regra(
                nome_regra
            )
        )

        return RegraParametrizada(
            alvo=alvo,
            tipo=tipo,
            valor=valor,
            regra_original=nome_regra,
        )

    def _quebrar_regra(
        self,
        nome_regra: str,
    ):

        nome_regra = self._norm(
            nome_regra
        )

        for tipo in self.TIPOS_ORDENADOS:

            sufixo = f"_{tipo}"

            if nome_regra.endswith(
                sufixo
            ):

                alvo = nome_regra[
                    :-len(sufixo)
                ]

                return (
                    alvo,
                    tipo,
                )

        tipos_formatados = (
            ", ".join(
                sorted(
                    self.TIPOS_VALIDOS
                )
            )
        )

        raise ValueError(
            f"Tipo de regra desconhecido "
            f"no Excel: '{nome_regra}'. "
            f"Certifique-se de que termina "
            f"com um dos tipos válidos: "
            f"{tipos_formatados}"
        )

    # ==================================================
    # UTILITÁRIOS
    # ==================================================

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
