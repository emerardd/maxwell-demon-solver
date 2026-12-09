# Maxwell's puzzling demon 求解器

给解谜游戏 *Maxwell's puzzling demon* 写的关卡解析器、规则模拟器和求解器。支持 w1 到 w3 的推动、热交换、粘性面、透明块和关卡嵌套机制，以及 w4 的活塞。已有 9 个 w4 教程关完成模拟求解和回放，游戏实测状态记录在解法库中。

## 目录结构

- [`mdemon/`](mdemon/) 包含关卡解析、规则模拟和求解代码。
- [`scripts/`](scripts/) 包含命令行工具，[`tests/`](tests/) 包含测试。
- [`solutions/`](solutions/) 保存解法库、攻略和连播路线。
- [`tools/explore/`](tools/explore/) 和 [`logs/`](logs/) 保存调查脚本和实验日志。

## 常用命令

从仓库根目录运行命令。将 `<游戏目录>` 替换为包含 `world/` 的游戏安装目录。

| 用途 | 命令 |
|---|---|
| 查看已保存的最短解及游戏内验证状态 | `python scripts/solutions.py list`（可加 `w4` 筛选） |
| 在游戏里通过后标记 | `python scripts/solutions.py verify w4-16` |
| 在游戏里自动回放已保存的解法 | `python scripts/solutions.py play w4-16` |
| 在游戏里连播一个世界的解法 | `python scripts/solutions.py tour w1` |
| 导出 TAS 脚本 | `python scripts/solutions.py tas w4-16` |
| 查内部 ID 对应的关卡位置和地图 | `python scripts/where_is.py "<游戏目录>" <id>` |
| 生成分步攻略 | `python scripts/show_solution.py "<游戏目录>" <id> [秒数]` |
| 求解单关（可从上一级关卡开始） | `python scripts/solve_one.py "<游戏目录>" <秒数> <id>[@上一级id]` |
| 批量求解一个世界 | `python -u scripts/run_world.py "<游戏目录>" w2 cell 60` |

教程关、字母关、性能分析和关卡调查工具见 [`scripts/`](scripts/)。

## 解法库和 TAS

通过模拟回放的解法保存在 `solutions/db.json`。游戏实测标记随具体解法保存，找到更短的解法后仍需实测新路线。

- **单关回放**仅支持 Windows。游戏窗口切到后台会暂停，按住 F8 停止。用 `--dry` 预览按键和等待时间，也可以在仓库根目录用 `timing.json` 覆盖默认等待时间。
- **世界连播**从世界地图起点开始，路线规划假定存档已经解开该世界。用 `--dry` 预览路线，用 `--replan` 忽略缓存，也可以用 `--budget` 调整每次搜索的时间。连播后按提示标记实测通过的关卡。
- **TAS 导出**将脚本写入 `solutions/tas/`。先在游戏里进入关卡，再用 TAS 工具播放。含进关动作的脚本中，`e` 的朝向仍待核对。[Maxwell-s-TAS-demon](https://github.com/WYXkk/Maxwell-s-TAS-demon)

## 测试

```bash
python -m unittest discover -s tests
```

将环境变量 `MXW_GAME_DIR` 设为游戏安装目录后，会额外检查真实关卡数据、教程求解及已有解法和连播路线的模拟回放。

## 文档

- [docs/format.md](docs/format.md)：游戏数据格式、关卡树、内部 id
- [docs/rules.md](docs/rules.md)：规则模型（单关内、关卡之间）、游戏内实测纠正过的规则、待确认的假设
- [docs/search.md](docs/search.md)：A*、剪枝、引导式搜索、分阶段子目标、自动推导
- [docs/results.md](docs/results.md)：实测通过的解法、教程关、批量结果、字母关和 w3-H
