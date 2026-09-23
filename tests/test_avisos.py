"""Los avisos que llegan antes de que la ventana exista."""

from __future__ import annotations

from ce_ce.ui.ventana import VentanaDeCharla


def test_un_aviso_temprano_no_rompe_la_ventana() -> None:
    """El dictado avisa mientras la ventana se arma: el aviso espera su turno.

    Pasó el 22/09/2026: con la escucha continua prendida y la máquina creída a
    batería, el aviso llegaba antes que la barra de avisos y Ce.Ce no abría.
    """
    ventana = VentanaDeCharla.__new__(VentanaDeCharla)
    ventana._avisos_pendientes = []
    VentanaDeCharla._avisar(ventana, "todavía no hay dónde mostrarlo")
    assert ventana._avisos_pendientes == ["todavía no hay dónde mostrarlo"]
