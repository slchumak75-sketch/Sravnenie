STYLE = """
QMainWindow, QWidget#workspace { background: #f0f4f8; color: #1d2b40; }
QWidget { font-family: 'Segoe UI', 'DejaVu Sans'; font-size: 12px; }
QFrame#topbar { background: #ffffff; border-bottom: 1px solid #dce4ed; }
QLabel#brand { font-size: 23px; font-weight: 700; color: #13273d; }
QLabel#subtitle { color: #7c8a9c; font-size: 11px; }
QLabel#brandMark { background: #176c5b; color: white; border-radius: 10px; font-size: 22px; font-weight: 700; }
QPushButton { background: #ffffff; color: #34445a; border: 1px solid #d2dce7; border-radius: 6px; padding: 7px 12px; font-weight: 600; }
QPushButton:hover { background: #f2f7fc; border-color: #9bafc5; }
QPushButton:pressed { background: #e4edf6; }
QPushButton:disabled { color: #a3adba; background: #f5f7fa; border-color: #e1e6ed; }
QPushButton#primary { background: #176c5b; border-color: #176c5b; color: #ffffff; }
QPushButton#primary:hover { background: #105848; }
QPushButton#primary:disabled { background: #a7c8c0; border-color: #a7c8c0; }
QPushButton#quiet { border: 0; background: transparent; color: #49627e; padding: 5px 8px; }
QPushButton#quiet:hover { background: #e8eff7; }
QFrame#controls { background: #f6f9fc; border-bottom: 1px solid #dce4ed; }
QLabel#controlLabel { color: #485b72; font-weight: 600; }
QLabel#explanation { color: #8491a3; font-size: 11px; }
QSpinBox { background: white; color: #176c5b; font-weight: 700; font-size: 15px; border: 1px solid #b6cfc8; border-radius: 5px; padding: 4px 7px; min-width: 78px; }
QComboBox { background: #ffffff; border: 1px solid #dce4ed; border-radius: 4px; padding: 4px 7px; color: #4d6179; }
QFrame#pane { background: #ffffff; border: 1px solid #d9e2ec; border-radius: 8px; }
QFrame#paneHead { background: #ffffff; border-bottom: 1px solid #e4eaf1; border-radius: 7px; }
QLabel#paneBadgeA { background: #e4f2ec; color: #176c5b; border-radius: 5px; padding: 5px 8px; font-weight: 700; }
QLabel#paneBadgeB { background: #e9eefb; color: #4d61ad; border-radius: 5px; padding: 5px 8px; font-weight: 700; }
QLabel#filename { color: #233b54; font-weight: 700; font-size: 13px; }
QLabel#fileinfo { color: #8a98a9; font-size: 11px; }
QLabel#paneFoot { color: #8090a2; font-size: 11px; padding: 3px 8px; }
QSplitter::handle:vertical { background: #eef3f8; height: 10px; }
QSplitter::handle:vertical:hover { background: #c9d9e7; }
QFrame#pairbar { background: #fff7dc; border: 1px solid #ecd894; border-radius: 6px; }
QLabel#pairtext { color: #6f5a1b; }
QStatusBar { background: #e9eff5; color: #60738b; border-top: 1px solid #d7e0ea; }
QProgressBar { border: 0; background: #e7edf3; height: 3px; }
QProgressBar::chunk { background: #2d907b; }
QScrollBar:vertical { background: #f4f7fa; width: 12px; margin: 0; }
QScrollBar::handle:vertical { background: #c7d2df; border-radius: 5px; min-height: 30px; margin: 2px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal { background: #f4f7fa; height: 12px; margin: 0; }
QScrollBar::handle:horizontal { background: #c7d2df; border-radius: 5px; min-width: 30px; margin: 2px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QToolTip { background: #192d43; color: #ffffff; border: 0; padding: 6px; }
"""
