# 山田凉桌面伙伴

Q 版山田凉，自制的《孤独摇滚！》桌面伙伴。待机时低头弹白色贝斯，抬头眨一下单眼。鼠标悬停时，她会比心踏步，最后害羞地摸摸头。

| 待机 | 悬停 |
| --- | --- |
| ![弹贝斯](previews/idle.gif) | ![比心踏步再摸头](previews/hover.gif) |

## 安装到 ChatGPT 桌面端

将 `pet.json` 和 `spritesheet.png` 一起放进本地 Codex 数据目录的 `pets/ryo-yamada/`。Windows 上的默认目录是 `%USERPROFILE%\.codex\pets\ryo-yamada\`。如果设置过 `CODEX_HOME`，用该目录下的 `pets`。然后打开 **设置 → 智能伙伴（Pets）**，刷新列表，选择「山田凉」。

也可以在仓库根目录用 Python 3 运行以下命令，安装脚本会先校验素材。

```powershell
python -m pip install -r requirements.txt
python tools/pet.py install
```

如果同名目录中已有不同版本，脚本会提示目录冲突，便于先备份已有素材。

## 安装到 MiniMax Code

桌宠功能需要 MiniMax Code v3.1.6 及以上。打开 **外观 → 导入**，同时选中仓库根目录的 `pet.json` 和 `spritesheet.png`，导入后在宠物列表里选择「山田凉」，再点面板右上角的「放到桌面」，她就会变成常驻桌面的透明悬浮窗。

素材本身已经符合 MiniMax Pet 的 v2 规格（1536 × 2288、8 × 11 网格、73 帧），导入时不需要改动任何文件。悬浮窗模式下把鼠标悬停在桌宠身上，会播放第 4 行的「比心踏步再摸头」动画。

### 桌面窗口辅助脚本

官方插件只拒绝「完全离开所有屏幕」的位移，所以这个无边框透明窗口可能半悬在屏幕外；拖拽时窗口还会被持续撑大，桌宠会因此脱离鼠标。仓库里有两个 Windows 脚本处理这些问题，只依赖 Python 3 标准库：

| 脚本 | 作用 |
| --- | --- |
| `tools/pet-boundary.py` | 后台看护：把桌宠精灵格限制在所在显示器的工作区内；拖拽期间钉住窗口尺寸、不碰位置（保证跟手）；松手后按锚点重建窗口（不回弹）。 |
| `tools/pet-size-fix.py` | 一次性修复：把被拉坏的悬浮窗几何复位，可选切换小/中/大三档。 |

```powershell
python tools/pet-boundary.py               # 常驻看护，Ctrl+C 退出
python tools/pet-boundary.py --once        # 只检查一次
python tools/pet-size-fix.py --size large  # 修复几何并切到大
```

`pet-boundary.py` 需要随系统启动才会一直生效：把一个指向 `pythonw.exe` 的快捷方式放进 Windows 启动文件夹，参数填脚本路径即可。两个脚本都从 `%USERPROFILE%\.minimax\v2\plugin-data\liveboards\minimax-pet\preferences.json` 读取当前尺寸偏好。数据目录不在默认位置时，给脚本传 `--data-dir <目录>` 或设置环境变量 `MINIMAX_DATA_DIR` 即可。读不到偏好文件时脚本不会猜尺寸：`pet-boundary.py` 待命、不动窗口，`pet-size-fix.py` 报错退出。

## 素材和工具

- `pet.json` 是本地安装配置，指向 v2 的 `spritesheet.png`。
- `spritesheet.png` 为 1536 × 2288 像素的透明 PNG，按 192 × 208 像素分格，包含 9 组动作和 16 个视线方向。
- `tools/pet.py` 可校验安装包，或根据精灵图重新绘制 GIF。桌面端的实际触发条件和播放策略由客户端控制。

```powershell
python tools/pet.py validate
python tools/pet.py preview
```

角色来自《孤独摇滚！》，贝斯外观参考动画里的白色 Precision Bass。[动画官方角色页](https://bocchi.rocks/omnibus/character/ryo.html)
