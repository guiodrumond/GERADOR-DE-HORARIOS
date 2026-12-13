import json
import logging
from pathlib import Path


class SolutionHintManager:
    """
    Gerencia uma solução anterior para uso como hint
    nas próximas execuções do CP-SAT.

    Primeira versão:
    - salva somente a posição escolhida dos blocos;
    - aplica hint somente nas variáveis dos blocos;
    - não inclui A DEFINIR;
    - não inclui planejamento coletivo;
    - não inclui variáveis auxiliares;
    - não congela nenhuma decisão.
    """

    def __init__(
        self,
        caminho="outputs/solver_hint.json",
    ):
        self.caminho = Path(caminho)

    # ==================================================
    # CARREGAR
    # ==================================================

    def carregar(self):
        if not self.caminho.exists():
            logging.info(
                "💡 Nenhum Solution Hint anterior encontrado."
            )
            return {}

        try:
            with self.caminho.open(
                "r",
                encoding="utf-8",
            ) as arquivo:
                dados = json.load(arquivo)

            if not isinstance(dados, dict):
                logging.warning(
                    "⚠️ Solution Hint inválido: "
                    "o conteúdo não é um dicionário."
                )
                return {}

            logging.info(
                f"💡 Solution Hint carregado: "
                f"{len(dados)} blocos."
            )

            return dados

        except Exception:
            logging.exception(
                "❌ Erro ao carregar Solution Hint."
            )
            return {}

    # ==================================================
    # APLICAR
    # ==================================================

    def aplicar(
        self,
        model,
        variables,
    ):
        """
        Aplica a última posição conhecida dos blocos
        como sugestão inicial para o CP-SAT.

        Para um bloco salvo como:

            BLOCO_X -> SEG_3

        aplicamos:

            SEG_3 = 1
            demais posições = 0

        Isso é somente HINT.

        Nenhuma dessas posições se torna obrigatória.
        """

        dados = self.carregar()

        if not dados:
            return {
                "blocos_carregados": 0,
                "blocos_aplicados": 0,
                "valores_sugeridos": 0,
                "ignorados": 0,
            }

        blocos_aplicados = 0
        valores_sugeridos = 0
        ignorados = 0

        for bloco_id, slot_salvo in dados.items():

            slots_dict = variables.get(bloco_id)

            if not slots_dict:
                ignorados += 1
                continue

            if slot_salvo not in slots_dict:
                ignorados += 1

                logging.debug(
                    f"Hint ignorado: "
                    f"{bloco_id} -> {slot_salvo} "
                    f"não é mais candidato."
                )

                continue

            blocos_aplicados += 1

            for slot_id, var in slots_dict.items():

                valor = (
                    1
                    if slot_id == slot_salvo
                    else 0
                )

                model.AddHint(
                    var,
                    valor,
                )

                valores_sugeridos += 1

        logging.info(
            f"💡 Solution Hint aplicado: "
            f"{blocos_aplicados}/{len(dados)} blocos, "
            f"{valores_sugeridos} valores sugeridos, "
            f"{ignorados} ignorados."
        )

        return {
            "blocos_carregados": len(dados),
            "blocos_aplicados": blocos_aplicados,
            "valores_sugeridos": valores_sugeridos,
            "ignorados": ignorados,
        }

    # ==================================================
    # EXTRAIR SOLUÇÃO
    # ==================================================

    def extrair(
        self,
        solver,
        variables,
    ):
        """
        Extrai da solução atual o slot escolhido
        de cada bloco.
        """

        dados = {}

        for bloco_id, slots_dict in variables.items():

            slot_escolhido = None

            for slot_id, var in slots_dict.items():

                try:
                    ativo = solver.BooleanValue(var)

                except Exception:
                    ativo = (
                        solver.Value(var) == 1
                    )

                if ativo:
                    slot_escolhido = slot_id
                    break

            if slot_escolhido is not None:
                dados[bloco_id] = slot_escolhido

        return dados

    # ==================================================
    # SALVAR
    # ==================================================

    def salvar(
        self,
        solver,
        variables,
    ):
        dados = self.extrair(
            solver=solver,
            variables=variables,
        )

        try:
            self.caminho.parent.mkdir(
                parents=True,
                exist_ok=True,
            )

            with self.caminho.open(
                "w",
                encoding="utf-8",
            ) as arquivo:
                json.dump(
                    dados,
                    arquivo,
                    ensure_ascii=False,
                    indent=2,
                    sort_keys=True,
                )

            logging.info(
                f"💾 Solution Hint salvo: "
                f"{len(dados)} blocos em "
                f"{self.caminho}."
            )

        except Exception:
            logging.exception(
                "❌ Erro ao salvar Solution Hint."
            )

        return dados

    # ==================================================
    # COMPARAR SOLUÇÃO COM HINT
    # ==================================================

    def comparar(
        self,
        solver,
        variables,
        dados_hint,
    ):
        """
        Mede quanto da solução sugerida foi mantido
        pelo Solver.
        """

        if not dados_hint:
            return {
                "mantidos": 0,
                "alterados": 0,
                "nao_aplicaveis": 0,
            }

        mantidos = 0
        alterados = 0
        nao_aplicaveis = 0

        for bloco_id, slot_hint in dados_hint.items():

            slots_dict = variables.get(bloco_id)

            if not slots_dict:
                nao_aplicaveis += 1
                continue

            var_hint = slots_dict.get(slot_hint)

            if var_hint is None:
                nao_aplicaveis += 1
                continue

            try:
                ativo = solver.BooleanValue(
                    var_hint
                )

            except Exception:
                ativo = (
                    solver.Value(var_hint) == 1
                )

            if ativo:
                mantidos += 1
            else:
                alterados += 1

        logging.info(
            f"💡 Aderência ao Solution Hint: "
            f"{mantidos} mantidos, "
            f"{alterados} alterados, "
            f"{nao_aplicaveis} não aplicáveis."
        )

        return {
            "mantidos": mantidos,
            "alterados": alterados,
            "nao_aplicaveis": nao_aplicaveis,
        }