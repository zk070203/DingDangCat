# 盯档猫 (DingDangCat)

> 轻量级 Windows 桌面新文件高亮定位与端侧智能归档助手。

## 核心功能

- **新文件无干扰高亮**：监听桌面新增文件，通过 `Win32 SysListView32` 跨进程坐标读取 + `OpenCV` 帧差兜底，弹出不挡鼠标点击、不改壁纸的穿透亮框，并支持近期记录一键重亮。
- **端侧多模态智能归档**：解析 Office XML、PDF、ZIP、电路工程与图像视觉特征，使用纯 `NumPy` 多层感知机在本地学习你的桌面文件夹结构，区分「推荐归入 / 保留桌面 / 空白清理」。
- **隐私脱敏与完全可逆**：账号/密钥类文件摘要自动脱敏隐藏；所有移动均需人工点击确认，支持防覆盖重命名、单步撤销与批量移回桌面。
- **双态 Q 弹桌面挂件**：内置「挥手跳跃」与「气鼓鼓按扁回弹」两种桌面挂件模式，搭配按下/松开双段小黄鸭音效。

## 界面预览

![设置与亮框预览](assets/preview_settings.png)

![按扁回弹动效对比](assets/preview_squish.png)

## 快速开始

```bash
pip install -r requirements.txt
python app_main.py
```

## 目录结构

```text
DingDangCat/
├── app_main.py          # 主程序入口
├── run_dingdangcat.bat  # Windows 一键启动脚本
├── core/                # 监听、双模定位、内容提取、MLP 分类、安全归档与音效
├── ui/                  # PyQt5 主工作台、穿透亮框与桌面挂件
├── tools/               # 素材抠图与音频构建脚本
└── assets/              # 图标、透明挂件精灵图与音效
```
