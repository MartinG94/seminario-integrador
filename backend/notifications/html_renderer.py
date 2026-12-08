"""Renderizador HTML institucional puro para notificaciones por correo de SGD-AVEIT.

Módulo libre de dependencias de Django para permitir su uso tanto desde servicios de
aplicación como desde la capa de dominio puro (`expedientes.domain`, `ranking.domain`).
"""

import html


def render_institutional_email_html(
    *,
    header_title: str = "A.V.E.I.T. — Tribunal de Disciplina",
    subtitle: str,
    greeting: str,
    intro_paragraphs: list[str],
    detail_rows: list[tuple[str, str, str | None]] | None = None,
    closing_paragraphs: list[str] | None = None,
    cta_label: str | None = None,
    cta_url: str | None = None,
    note: str | None = None,
    accent_color: str = "#0b3c5d",
) -> str:
    """Renderiza plantilla HTML institucional unificada para notificaciones SGD-AVEIT."""
    intro_html = "".join(f"<p>{html.escape(p)}</p>" for p in intro_paragraphs if p and p.strip())

    rows_html = ""
    if detail_rows:
        items = []
        for label, value, color in detail_rows:
            val_style = f" color: {html.escape(color)};" if color else ""
            items.append(
                f'<p style="margin: 4px 0;{val_style}">'
                f"<strong>{html.escape(label)}:</strong> {html.escape(value)}</p>"
            )
        accent = html.escape(accent_color)
        rows_html = (
            f'<div style="background-color: #f8f9fa; border-left: 4px solid {accent}; '
            f'padding: 12px; margin: 16px 0;">{"".join(items)}</div>'
        )

    closing_html = "".join(
        f"<p>{html.escape(p)}</p>" for p in (closing_paragraphs or []) if p and p.strip()
    )

    cta_html = ""
    if cta_label and cta_url:
        cta_html = (
            '<div style="text-align: center; margin: 24px 0;">'
            f'<a href="{html.escape(cta_url, quote=True)}" '
            f'style="background-color: {html.escape(accent_color)}; color: #ffffff; '
            "padding: 12px 24px; text-decoration: none; border-radius: 4px; "
            f'font-weight: bold; display: inline-block;">{html.escape(cta_label)}</a>'
            "</div>"
        )

    note_html = (
        f'<p style="font-size: 12px; color: #7f8c8d;">{html.escape(note)}</p>' if note else ""
    )

    return (
        '<!DOCTYPE html><html lang="es"><head><meta charset="utf-8"></head><body>'
        '<div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; '
        'color: #2c3e50;">'
        f'<div style="background-color: {html.escape(accent_color)}; padding: 20px; '
        'text-align: center; color: #ffffff;">'
        f'<h2 style="margin: 0;">{html.escape(header_title)}</h2>'
        f'<p style="margin: 5px 0 0 0; font-size: 14px;">{html.escape(subtitle)}</p>'
        "</div>"
        '<div style="padding: 24px; border: 1px solid #e0e0e0; background-color: #ffffff;">'
        f"<p>{html.escape(greeting)}</p>"
        f"{intro_html}"
        f"{rows_html}"
        f"{closing_html}"
        f"{cta_html}"
        f"{note_html}"
        "</div>"
        '<div style="background-color: #f1f1f1; padding: 12px; text-align: center; '
        'font-size: 12px; color: #7f8c8d;">'
        "Asociación Vocacional de Estudiantes e Ingenieros Tecnológicos — UTN FRC"
        "</div>"
        "</div></body></html>"
    )
