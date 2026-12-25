"""Shared colors and spacing for the settings window."""

COLORS = {
    "window": "#202020",
    "surface": "#2b2b2b",
    "surface_alt": "#343434",
    "border": "#404040",
    "text": "#f3f3f3",
    "muted": "#aaaaaa",
    "accent": "#60cdff",
    "accent_text": "#101010",
    "selection": "#323232",
    "disabled": "#777777",
    "switch_off": "#535353",
    "preview_top": "#423d48",
    "preview_bottom": "#1e2732",
    "default_background": "#0a0a0c",
    "white": "#ffffff",
}

SPACING = {
    "none": 0,
    "xs": 4,
    "sm": 8,
    "md": 12,
    "lg": 16,
    "xl": 24,
}

STYLESHEET = f"""
QWidget {{
    background: {COLORS['window']};
    color: {COLORS['text']};
    font-family: "Segoe UI Variable Text", "Segoe UI";
    font-size: 10pt;
}}
QLabel#appTitle {{ font-size: 20pt; font-weight: 600; }}
QLabel#muted {{ color: {COLORS['muted']}; }}
QLabel#pageTitle {{ font-size: 21pt; font-weight: 600; }}
QLabel#appName {{ font-size: 12pt; font-weight: 600; padding: 4px 8px; }}
QListWidget {{ background: transparent; border: none; outline: none; }}
QListWidget::item {{
    padding: 9px 8px;
    border-radius: 5px;
    border-left: 3px solid transparent;
}}
QListWidget::item:hover {{ background: #2d2d2d; }}
QListWidget::item:selected {{
    background: {COLORS['selection']};
    color: {COLORS['text']};
    border-left: 3px solid {COLORS['accent']};
}}
QGroupBox {{
    background: {COLORS['surface']};
    border: 1px solid #1d1d1d;
    border-radius: 8px;
    margin-top: 30px;
    padding: 10px 12px;
    font-size: 10.5pt;
    font-weight: 600;
}}
QGroupBox::title {{ subcontrol-origin: margin; left: 2px; top: 4px; }}
QGroupBox QWidget {{ background: {COLORS['surface']}; font-size: 10pt; font-weight: 400; }}
QGroupBox QFrame#tile, QGroupBox QFrame#tile QWidget {{
    background: {COLORS['surface_alt']};
    border-radius: 6px;
}}
QComboBox QAbstractItemView {{
    background: {COLORS['surface']};
    border: 1px solid {COLORS['border']};
    selection-background-color: {COLORS['surface_alt']};
    outline: none;
}}
QComboBox, QSpinBox, QLineEdit {{
    background: {COLORS['surface_alt']};
    border: 1px solid {COLORS['border']};
    border-radius: 6px;
    min-height: 28px;
    padding: 2px 8px;
}}
QComboBox:focus, QSpinBox:focus, QLineEdit:focus {{
    border-bottom: 2px solid {COLORS['accent']};
}}
QComboBox:disabled, QSpinBox:disabled {{ color: {COLORS['disabled']}; }}
QPushButton {{
    background: {COLORS['surface_alt']};
    border: 1px solid {COLORS['border']};
    border-radius: 6px;
    min-height: 32px;
    padding: 0 18px;
}}
QPushButton:hover {{ background: {COLORS['selection']}; }}
QToolButton#advancedToggle {{
    background: transparent;
    border: none;
    text-align: left;
    font-weight: 600;
    padding: 8px 4px;
}}
QPushButton:checked {{
    background: {COLORS['accent']};
    color: {COLORS['accent_text']};
}}
QScrollArea {{ border: none; background: transparent; }}
QScrollBar:vertical {{ width: 10px; background: transparent; }}
QScrollBar::handle:vertical {{
    background: {COLORS['border']};
    border-radius: 4px;
    min-height: 24px;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QSlider::groove:horizontal {{
    height: 4px;
    background: {COLORS['border']};
    border-radius: 2px;
}}
QSlider::sub-page:horizontal {{
    background: {COLORS['accent']};
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    width: 12px;
    margin: -8px 0;
    border: 4px solid #454545;
    border-radius: 10px;
    background: {COLORS['accent']};
}}
"""
