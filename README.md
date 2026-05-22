# Video Archive Manager — 视频档案管理器

## 项目概述

一款基于 PySide6 的桌面应用，用于管理分散在本地目录及移动存储设备中的视频档案。支持自动扫描建档、在线元数据获取、去重检测、按女优/标签归档整理。

---

## 需求分析

| ID | 功能 | 描述 |
|----|------|------|
| F1 | 多源扫描建档 | 扫描指定本地目录 + 多个移动存储设备中的视频文件，建立可持久化的档案库 |
| F2 | 在线元数据获取 | 根据文件名到网络搜索女优、片名、番号、年份、标签（可插拔架构） |
| F3 | 去重/相似分析 | 三级检测：完全重复(同哈希)、高相似(同番号)、疑似相似(文件名>85%)，推荐删除并需用户确认 |
| F4 | 搜索与排序 | 按女优名、标签、番号、年份等维度搜索和排序 |
| F5 | 批量移动整理 | 选定文件批量或单个移动到指定目录，支持按女优自动归集 |
| F6 | 库自动更新 | 文件移动/删除后通过 watchdog 自动同步数据库 |

---

## 系统架构

```
┌─────────────────────────────────────────────────────┐
│                   UI Layer (PySide6)                  │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌─────────┐ │
│  │ 主浏览窗口 │ │ 搜索面板  │ │ 去重审查  │ │ 导入向导 │ │
│  └──────────┘ └──────────┘ └──────────┘ └─────────┘ │
├─────────────────────────────────────────────────────┤
│                 Service Layer                        │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐             │
│  │ScanService│ │ScrapeSvc │ │DedupSvc  │             │
│  │ 扫描/监控 │ │ 元数据获取│ │ 去重/相似 │             │
│  └──────────┘ └──────────┘ └──────────┘             │
│  ┌──────────┐ ┌──────────┐                          │
│  │OrganizeSvc│ │StorageMgr│                          │
│  │ 移动/归档 │ │ 设备管理  │                          │
│  └──────────┘ └──────────┘                          │
├─────────────────────────────────────────────────────┤
│                 Data Layer (SQLAlchemy)               │
│  ┌──────────────────────────────────────────────────┐│
│  │                  SQLite                          ││
│  │  videos │ actresses │ tags │ devices │ dirs       ││
│  └──────────────────────────────────────────────────┘│
├─────────────────────────────────────────────────────┤
│                 External                              │
│  ┌────────┐  ┌────────┐  ┌──────────────────────┐   │
│  │ FFmpeg  │  │ httpx  │  │ watchdog (filesystem) │   │
│  └────────┘  └────────┘  └──────────────────────┘   │
└─────────────────────────────────────────────────────┘
```

---

## 功能模块设计

### 1. File Scanner（文件扫描器）
- 递归扫描，支持 mp4/avi/mkv/wmv/mov/flv/ts/m4v/webm
- 文件哈希：SHA256 头尾各 1MB（大文件快速去重）
- FFmpeg 提取：时长、分辨率、编码、码率
- 缩略图：FFmpeg 截取第 10 秒画面，320px 宽度
- 增量扫描：新文件入库，已有文件跳过

### 2. Storage Manager（存储设备管理器）
- 记录每个存储设备：卷标、盘符、类型、最后在线时间
- Windows: ctypes 检测本地/可移动/网络驱动器
- Linux/macOS: df 命令枚举挂载点
- 断连状态标记为"离线"

### 3. Metadata Scraper（元数据抓取器）
- `BaseScraper` 抽象类：用户自行实现 search() 方法
- 文件名番号解析：支持 ABC-123, ABC123, 123ABC-456 等格式
- `ScraperManager` 管理多个 scraper，含 7 天本地缓存
- 搜索结果合并去重

### 4. Dedup Engine（去重引擎）
- **完全重复**：同哈希 → 建议删除副本
- **高相似**：同番号 → 建议保留高清版本
- **疑似相似**：文件名相似度 > 85% → 建议人工审查
- 推荐保留策略：分辨率更高 + 文件更大

### 5. File Organizer（文件整理器）
- 目标模板：`{目标根}/{女优名}/{番号} - {标题}.{ext}`
- 移动前预览变更列表
- 执行后记录操作日志（支持批量回滚）
- 自动处理路径安全字符过滤

### 6. Auto Sync（自动同步）
- watchdog 监听已建档目录的文件变动
- 防抖处理：文件写入完成 2 秒后才处理
- 文件删除 → 从数据库移除
- 新文件 → 触发增量扫描

---

## 数据库设计

```
videos:          id, file_path, file_name, file_size, file_hash,
                 duration, width, height, codec, bitrate,
                 thumbnail_path, title, code_number, release_year,
                 source_device_id, is_offline, created_at, updated_at

actresses:       id, name, name_jp, aliases, thumbnail_url
video_actresses: video_id, actress_id (关联表)
tags:            id, tag_name, category
video_tags:      video_id, tag_id (关联表)
storage_devices: id, volume_name, volume_serial, drive_letter, device_type, last_seen
scan_directories: id, path, storage_device_id, enabled
operation_log:   id, video_id, operation, old_path, new_path, created_at
```

---

## 技术栈

| 层 | 技术 | 原因 |
|----|------|------|
| UI | PySide6 | 原生桌面体验，表格/树/缩略图天然适合文件管理 |
| 数据库 | SQLite + SQLAlchemy | 零配置，便携，ORM 灵活查询 |
| 视频分析 | FFmpeg (ffprobe) | 行业标准，格式支持完整 |
| 哈希 | hashlib (SHA256) | 部分文件哈希，大文件快速 |
| 文件监控 | watchdog | 跨平台，事件驱动 |
| 网络 | httpx + BeautifulSoup | 异步 HTTP + HTML 解析 |
| 打包 | PyInstaller | 单 exe 分发 |

---

## 项目结构

```
video-manager/
├── main.py                  # 入口，应用启动
├── config.py                # 配置管理（目录、扩展名、路径）
├── models.py                # SQLAlchemy 数据模型（7 个表）
├── database.py              # 数据库初始化 + Session 管理
├── requirements.txt         # Python 依赖
├── video-manager.spec       # PyInstaller 打包配置
├── services/
│   ├── scanner.py           # 文件扫描服务
│   ├── ffmpeg_utils.py      # FFmpeg 元数据提取 + 缩略图
│   ├── hash_utils.py        # 快速文件哈希
│   ├── dedup.py             # 去重引擎（三级检测）
│   ├── organizer.py         # 文件整理服务（预览/执行/回滚）
│   ├── watcher.py           # watchdog 文件系统监控
│   └── device_manager.py    # 存储设备检测
├── scraper/
│   ├── base.py              # 抽象基类 + 番号正则
│   ├── code_parser.py       # 文件名番号识别
│   └── manager.py           # 多源抓取管理 + 缓存
├── ui/
│   ├── main_window.py       # 主窗口（菜单、布局、交互）
│   └── widgets/
│       ├── directory_tree.py # 左侧目录树
│       ├── search_bar.py     # 搜索栏 + 筛选
│       ├── video_table.py    # 表格列表视图
│       ├── video_grid.py     # 缩略图网格视图
│       └── detail_panel.py   # 视频详情面板
└── resources/
    └── app.ico              # 应用图标
```

---

## 安装与运行

### 前置条件
- Python 3.9+
- FFmpeg（需在 PATH 中可用）

### 安装
```bash
cd video-manager
pip install -r requirements.txt
```

### 运行
```bash
python main.py
```

### 打包为 exe
```bash
pyinstaller video-manager.spec
```

---

## 使用流程

1. **添加目录**：菜单 → 文件 → 添加扫描目录（可多个，含移动存储）
2. **扫描建档**：点击"扫描"按钮，等待完成
3. **元数据获取**：实现自定义 `BaseScraper` 子类，注册到 `ScraperManager`
4. **搜索浏览**：按文件名/番号/女优搜索，切换列表/缩略图视图
5. **去重分析**：工具 → 去重分析，查看重复和相似视频，确认删除
6. **整理归档**：工具 → 整理文件，选择目标目录和命名模板，执行移动

---

## 扩展指南

### 添加元数据源

```python
from scraper.base import BaseScraper, ScrapeResult
from scraper.manager import ScraperManager

class MyScraper(BaseScraper):
    @property
    def name(self): return "my_source"

    def search(self, code_number: str) -> ScrapeResult | None:
        # 实现你的搜索逻辑
        # 返回 ScrapeResult 或 None
        pass

# 注册
manager = ScraperManager()
manager.register(MyScraper())
```
