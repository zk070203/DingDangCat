from __future__ import annotations

FLUENT_QSS = """
* {
    font-family: "MiSans", "幼圆", "Microsoft YaHei UI", sans-serif;
}

QMainWindow, QWidget#RootCanvas {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #EDF3FF, stop:1 #F5F8FF);
    color: #1E2B58;
    font-size: 15px;
}

QFrame#Sidebar {
    background-color: #F8FAFF;
    border-right: 1px solid #DFE8F8;
}

QLabel {
    font-family: "MiSans", "幼圆", "Microsoft YaHei UI", sans-serif;
    color: #1E2B58;
    font-size: 15px;
}

QLabel#BrandTitle {
    font-family: "幼圆", "阿里妈妈数黑体", "MiSans", sans-serif;
    font-size: 22px;
    font-weight: 800;
    color: #1E2B58;
}

QLabel#BrandSub {
    font-family: "演示流云楷", "方正舒体", "幼圆", sans-serif;
    font-size: 15px;
    color: #4B5E86;
}

QPushButton {
    font-family: "MiSans", "幼圆", "Microsoft YaHei UI", sans-serif;
    font-size: 15px;
}

QPushButton[nav="true"] {
    text-align: left;
    padding: 12px 16px;
    border: none;
    border-radius: 13px;
    font-size: 16px;
    font-weight: 600;
    color: #475569;
    background-color: transparent;
}

QPushButton[nav="true"]:hover {
    background-color: #E7EFFD;
    color: #1E2B58;
}

QPushButton[nav="true"][active="true"] {
    background-color: #DCE8FF;
    color: #1E2B58;
    font-weight: 700;
}

QFrame[card="true"] {
    background-color: #FFFFFF;
    border: 1px solid #E3ECFA;
    border-radius: 18px;
}

QLabel#PageTitle {
    font-family: "幼圆", "阿里妈妈数黑体", "MiSans", sans-serif;
    font-size: 25px;
    font-weight: 800;
    color: #1E2B58;
}

QLabel#PageSubtitle {
    font-size: 15px;
    color: #52627A;
}

QLabel#PlayfulTag {
    font-family: "演示流云楷", "方正舒体", "幼圆", sans-serif;
    font-size: 21px;
    color: #2B3A67;
}

QPushButton#PlayfulLinkBtn {
    font-family: "演示流云楷", "方正舒体", "幼圆", sans-serif;
    font-size: 21px;
    color: #1E2B58;
    background-color: transparent;
    border: none;
    padding: 4px 10px;
}

QPushButton#PlayfulLinkBtn:hover {
    color: #3B82F6;
    background-color: #E2ECFF;
    border-radius: 10px;
}

QLabel#CardSectionTitle {
    font-family: "幼圆", "阿里妈妈数黑体", "MiSans", sans-serif;
    font-size: 18px;
    font-weight: 700;
    color: #1E2B58;
}

QLabel#MetricValue {
    font-family: "阿里妈妈数黑体", "幼圆", "MiSans", sans-serif;
    font-size: 28px;
    font-weight: 800;
    color: #1E2B58;
}

QLabel#MetricLabel {
    font-size: 15px;
    font-weight: 500;
    color: #52627A;
}

QPushButton#PrimaryBtn {
    background-color: #3B82F6;
    color: #FFFFFF;
    border: none;
    border-radius: 12px;
    padding: 10px 18px;
    font-size: 15px;
    font-weight: 700;
}

QPushButton#PrimaryBtn:hover {
    background-color: #2563EB;
}

QPushButton#AmberBtn {
    background-color: #FFB800;
    color: #1E2B58;
    border: 2px solid #1E2B58;
    border-radius: 12px;
    padding: 9px 18px;
    font-size: 15px;
    font-weight: 800;
}

QPushButton#AmberBtn:hover {
    background-color: #F59E0B;
}

QPushButton#SecondaryBtn {
    background-color: #FFFFFF;
    color: #1E2B58;
    border: 1px solid #CFDDF2;
    border-radius: 11px;
    padding: 8px 16px;
    font-size: 14px;
    font-weight: 600;
}

QPushButton#SecondaryBtn:hover {
    background-color: #F0F5FF;
    border-color: #93B4EB;
}

QPushButton#SmallActionBtn {
    background-color: #E8F0FE;
    color: #1E40AF;
    border: none;
    border-radius: 9px;
    padding: 6px 12px;
    font-size: 14px;
    font-weight: 700;
}

QPushButton#SmallActionBtn:hover {
    background-color: #D2E3FC;
}

/* 小鲸鱼同款滑块 */
QSlider::groove:horizontal {
    height: 8px;
    background: #DCE7F9;
    border-radius: 4px;
}

QSlider::sub-page:horizontal {
    background: #7FA7EC;
    border-radius: 4px;
}

QSlider::handle:horizontal {
    background: #1E2B58;
    border: 3px solid #FFFFFF;
    width: 18px;
    height: 18px;
    margin: -7px 0;
    border-radius: 12px;
}

QSlider::handle:horizontal:hover {
    background: #2563EB;
}

/* 清爽圆角下拉框 */
QComboBox {
    background-color: #F8FAFF;
    border: 1px solid #D5E2F5;
    border-radius: 11px;
    padding: 6px 12px;
    min-height: 26px;
    font-size: 14px;
    color: #1E2B58;
}

QComboBox:hover {
    border-color: #7FA7EC;
}

QComboBox::drop-down {
    border: none;
    width: 28px;
}

QCheckBox {
    font-family: "MiSans", "幼圆", "Microsoft YaHei UI", sans-serif;
    font-size: 15px;
    color: #1E2B58;
    spacing: 10px;
}

QCheckBox::indicator {
    width: 20px;
    height: 20px;
    border-radius: 6px;
    border: 2px solid #93B4EB;
    background-color: #FFFFFF;
}

QCheckBox::indicator:checked {
    background-color: #1E2B58;
    border-color: #1E2B58;
}

QTableWidget {
    background-color: #FFFFFF;
    border: 1px solid #E3ECFA;
    border-radius: 14px;
    gridline-color: #F1F5F9;
    font-size: 14px;
    color: #1E2B58;
    selection-background-color: #EEF4FF;
    selection-color: #1E2B58;
    outline: none;
}

QTableWidget::item:focus {
    outline: none;
    border: none;
}

QHeaderView::section {
    background-color: #F5F8FF;
    color: #475569;
    font-family: "幼圆", "MiSans", sans-serif;
    font-weight: 700;
    font-size: 14px;
    padding: 10px 10px;
    border: none;
    border-bottom: 1px solid #E3ECFA;
}

QScrollArea {
    border: none;
    background: transparent;
}
"""
