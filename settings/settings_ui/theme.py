"""Shared colors and spacing for the settings window."""

DARK = {
    "window": "#121314", "surface": "#1b1c1d", "surface_alt": "#26272b",
    "field": "#0d0e0f", "border": "#323339", "text": "#e3e2e3",
    "muted": "#b4b7c6", "accent": "#b2c5ff", "accent_text": "#002b72",
    "selection": "#2c2f3b", "disabled": "#777777", "switch_off": "#4a4c55",
    "preview_top": "#423d48", "preview_bottom": "#1e2732",
    "default_background": "#0a0a0c", "white": "#ffffff",
}
LIGHT = {
    **DARK,
    "window": "#faf9fa", "surface": "#ffffff", "surface_alt": "#efedee",
    "field": "#ffffff", "border": "#c3c6d6", "text": "#1b1c1d",
    "muted": "#424654", "accent": "#0b57d0", "accent_text": "#ffffff",
    "selection": "#dfe2f3", "disabled": "#9a9a9a", "switch_off": "#8d90a0",
}
COLORS = dict(DARK)  # the active palette, shared by every custom widget


def use_theme(name):
    """Switch the shared palette to "light" or "dark"."""
    COLORS.update(LIGHT if name == "light" else DARK)


SPACING = {
    "none": 0,
    "xs": 4,
    "sm": 8,
    "md": 12,
    "lg": 16,
    "xl": 24,
}

def build_stylesheet():
    c = COLORS
    return f"""
QWidget {{
    background: {c['window']}; color: {c['text']};
    font-family: "Segoe UI Variable Text", "Segoe UI"; font-size: 10pt;
}}
QLabel {{ background: transparent; }}
QFrame#header, QFrame#sidePane, QFrame#previewPane {{ background: {c['surface']}; }}
QFrame#header {{ border-bottom: 1px solid {c['border']}; }}
QFrame#sidePane {{ border-right: 1px solid {c['border']}; }}
QFrame#previewPane {{ border-left: 1px solid {c['border']}; }}
QFrame#rule {{ background: {c['border']}; max-height: 1px; }}
QLabel#appName {{ font-size: 14pt; font-weight: 600; }}
QLabel#appTitle {{ font-size: 20pt; font-weight: 600; }}
QLabel#pageTitle {{ font-size: 18pt; font-weight: 600; }}
QLabel#previewTitle {{ font-size: 11.5pt; font-weight: 600; }}
QLabel#muted {{ color: {c['muted']}; }}
QLabel#chip {{
    border: 1px solid {c['border']}; border-radius: 13px; padding: 4px 12px;
    font-size: 9pt;
}}
QListWidget {{ background: transparent; border: none; outline: none; }}
QListWidget::item {{ padding: 8px; border-radius: 10px; }}
QListWidget::item:hover {{ background: {c['surface_alt']}; }}
QListWidget::item:selected {{ background: {c['selection']}; color: {c['accent']}; }}
QListWidget::item:disabled {{ background: transparent; color: {c['muted']}; }}
QGroupBox {{
    background: {c['surface']}; border: 1px solid {c['border']};
    border-radius: 16px; margin: 0; padding: 40px 6px 6px 6px;
    font-size: 11.5pt; font-weight: 600;
}}
QGroupBox::title {{
    subcontrol-origin: border; subcontrol-position: top left;
    left: 16px; top: 14px;
}}
QGroupBox QWidget {{ background: {c['surface']}; font-size: 10pt; font-weight: 400; }}
QGroupBox QLabel#muted {{ font-size: 9pt; }}
QComboBox QAbstractItemView {{
    background: {c['surface']}; border: 1px solid {c['border']};
    selection-background-color: {c['selection']}; selection-color: {c['text']};
}}
QComboBox, QSpinBox, QLineEdit, QGroupBox QComboBox, QGroupBox QSpinBox,
QGroupBox QLineEdit {{
    background: {c['field']}; border: 1px solid {c['border']};
    border-radius: 10px; min-height: 28px; padding: 2px 10px;
}}
QComboBox:focus, QSpinBox:focus, QLineEdit:focus {{ border-color: {c['accent']}; }}
QComboBox:disabled, QSpinBox:disabled {{ color: {c['disabled']}; }}
QPushButton, QGroupBox QPushButton {{
    background: {c['surface_alt']}; border: 1px solid {c['border']};
    border-radius: 16px; min-height: 30px; padding: 0 16px;
}}
QPushButton:hover {{ background: {c['selection']}; }}
QPushButton:checked {{ background: {c['accent']}; color: {c['accent_text']}; }}
QToolButton#advancedToggle {{
    background: transparent; border: none; text-align: left;
    font-weight: 600; padding: 8px 4px;
}}
QScrollArea {{ border: none; background: transparent; }}
QScrollBar:vertical {{ width: 10px; background: transparent; }}
QScrollBar::handle:vertical {{
    background: {c['border']}; border-radius: 4px; min-height: 24px;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QSlider::groove:horizontal {{
    height: 4px; background: {c['border']}; border-radius: 2px;
}}
QSlider::sub-page:horizontal {{ background: {c['accent']}; border-radius: 2px; }}
QSlider::handle:horizontal {{
    width: 14px; margin: -5px 0; border-radius: 7px; background: {c['accent']};
}}
"""
