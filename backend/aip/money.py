"""Formato de importes en español, igual en documentos, motivos y avisos."""


def euros(value: float, decimals: int = 2, signed: bool = False) -> str:
    text = f"{value:{'+' if signed else ''},.{decimals}f}"
    return text.translate(str.maketrans(",.", ".,")) + " EUR"
