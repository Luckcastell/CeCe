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


def test_google_drive_en_prueba_avisa_un_dia_antes_de_vencer() -> None:
    """El proyecto de Google Cloud quedó «En prueba»: el acceso vence a los 7
    días (27/09/2026)."""
    from datetime import datetime, timedelta

    from ce_ce.core.avisos import aviso_de_google_drive

    conectada = datetime(2026, 9, 27, 10, 0)
    assert aviso_de_google_drive(None, conectada) is None
    assert aviso_de_google_drive(conectada, conectada + timedelta(days=5)) is None
    manana = aviso_de_google_drive(conectada, conectada + timedelta(days=6, hours=1))
    assert manana is not None and "vence" in manana and "Reconectar" in manana
    vencida = aviso_de_google_drive(conectada, conectada + timedelta(days=8))
    assert vencida is not None and vencida.startswith("Venció")
