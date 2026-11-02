# Maxwell's puzzling demon 求解器

给解谜游戏 *Maxwell's puzzling demon* 写的关卡解析器、规则模拟器和求解器。目前覆盖 w1 到 w3 的推动、热交换、粘性面、透明块和关卡嵌套机制，并已实现 w4 活塞及其 9 个教程的模拟求解与回放。每条解法的游戏实测状态记录在解法库中。

## 目录结构

```
mdemon/            核心库
  mxw.py             关卡文件格式（world/*.mxw、structure.json）
  sim.py             单个关卡内的规则：推动、粘连、销毁、热交换、胜负
  world.py           关卡之间的规则：进入路径、进出关卡、重置、外界温度
  prune.py           静态推动距离表、启发值（可采纳的和引导式的）、死局剪枝
  solver.py          A* 搜索、solve_any、回放
  catalog.py         世界和关卡列表
  staged.py          分阶段子目标搜索
  derive.py          自动推导腾挪关的终局布局和阶段顺序
  report.py          分步攻略输出
  context.py         从上一级关卡里"刚进入"的状态开始求解
scripts/           命令行工具（见下）
tools/explore/     逆向文件格式和调查个别关卡时用的一次性脚本
tests/test_sim.py  规则测试 + 游戏数据测试
docs/              详细文档
logs/              批量求解和实验的日志
solutions/         分步攻略
```

## 常用命令

下面的 `<游戏目录>` 是游戏安装目录，例如 `D:\Program Files (x86)\Steam\steamapps\common\Maxwell's puzzling demon`。

日常验证：不设 `MXW_GAME_DIR` 时只跑规则测试，不到 1 秒；设了以后会加上解析覆盖率检查、w1–w3 全部教程关的求解与回放，以及 w1 第 15 关的自动推导，约 65 秒。

```bash
python -m unittest discover -s tests
```

| 用途 | 命令 |
|---|---|
| 解法库：每关最优解和游戏内验证情况 | `python scripts/solutions.py list [w4]` |
| 在游戏里通过后标记 | `python scripts/solutions.py verify w4-16` |
| 在游戏里自动按键回放最优解（见下） | `python scripts/solutions.py play w4-16` |
| 在游戏里连播一整个世界（见下） | `python scripts/solutions.py tour w1` |
| 导出 TAS 脚本（见下） | `python scripts/solutions.py tas w4-16` |
| 查某个内部 id 在游戏里的位置和地图 | `python scripts/where_is.py <游戏目录> <id>` |
| 生成一关的分步攻略 | `python scripts/show_solution.py <游戏目录> <id> [秒数]` |
| 求解单关（可指定上一级作为范围） | `python scripts/solve_one.py <游戏目录> <秒数> <id>[@上一级id] ...` |
| 只跑某个世界的教程关 | `python -u scripts/run_tutorials.py <游戏目录> w3 15` |
| 批量求解一个世界 | `python -u scripts/run_world.py <游戏目录> w2 cell 60` |
| 批量求解字母关 | `python -u scripts/run_extras.py <游戏目录> 60` |
| 分阶段子目标求解 | `python -u scripts/subgoal.py <游戏目录> <id> 30 体@x,y:C / ...` |
| 自动推导腾挪关 | `python -u scripts/derive.py <游戏目录> <id> 30 --out <文件>` |
| 逐步回放解法 | `python scripts/trace_plan.py <游戏目录> <id>` |
| 对比搜索配置 | `python scripts/bench.py <游戏目录> <秒数> <id> ...` |
| 看关卡网格 / 关卡树 | `python scripts/show_level.py <游戏目录> <id>`，`python scripts/show_tree.py <游戏目录> <深度> <id>` |
| 搜索开销统计 / 性能分析 | `scripts/search_stats.py`，`scripts/prof_solver.py` |
| 某关真关卡块周围 / 恶魔能走到哪 | `scripts/near_block.py`，`scripts/map_reach.py` |

批量求解很耗时，在后台跑并把日志写进 `logs/`。

## 解法库和 TAS

`solve_one.py`、`run_world.py`、`run_tutorials.py`、`run_extras.py`、`show_solution.py`、`bench.py` 解出并回放成功的解法，都会自动存进 `solutions/db.json`（`mdemon/store.py`）。同一关的所有不同解法都会保留下来，步数最少的就是最优解。在游戏里照着走通以后，用 `solutions.py verify` 标记，标记跟着那一条具体的解法走；以后找到更短的解时，列表会显示"旧解已通过，最优解未验证"。

`solutions.py play` 直接在游戏里回放最优解（`mdemon/play.py`，只支持 Windows）：先在规则模拟里回放一遍，知道每一键之后活塞要多动几次、是不是过关或进出关卡，据此决定每一键之后等多久。只有游戏窗口（`Maxwell's_demon.exe`）在前台时才发按键，中途切走会自动暂停，按住 F8 停止。播放完会问是否过关，回答 y 就标为游戏内已通过。等待时间的默认值在 `play.TIMING`，可以在仓库根目录建一个 `timing.json` 覆盖（不进仓库），加 `--dry` 则只打印按键和等待时间。默认等待时间已在游戏里实测可用（w4-16，65 键，含一次活塞动作）。

`solutions.py tour w1` 一次连播整个世界的数字关和字母关：在游戏里进入那个世界、停在世界地图起点再运行。世界地图本身也是谜题（比如 w1 起点房间被一列热块挡住，要用解开后变冷的关卡块去处理），而且每次退出关卡都会复原，所以去每个关卡块的路线都用求解器在地图上搜出来（先搜索只进入目标关的路线，失败后再尝试借其他关卡进入、退出，改变恶魔在地图上的位置；每次搜索各有 `--budget` 指定的预算）。只有恶魔旁边恰好挨着一个关卡块时才按 E（`World.unambiguous`），因为游戏会进编号最小的那个，这个编号顺序还没建模。路线规划一次后存在 `solutions/tours/<世界>.json`；解法和导航版本相同时，先模拟回放检查整条按键路线，再复用缓存。`--replan` 强制重新规划；明确给出与缓存不同的 `--budget` 也会重新规划，不给则沿用缓存（不论当时的预算）。规划时假定存档里这个世界已经全部解开。播完问从第几关开始出错，之前的关全部标为已通过。目前 w1 能连播 14 关（已在游戏里全部通过），w2 缓存可连播 9 关，w3 可连播 5 关（578 键，约 2.1 分钟）。w2、w3 路线仅通过模拟回放，仍待游戏实测。跳过原因会区分搜索耗尽（`exhausted`，仅针对当前模型和限制）、超时（`timeout`）、状态上限（`state_limit`）和其他搜索错误（`error`）。

`python scripts/solutions.py diagnose w3 w3-2 --budget 5` 从世界地图起点对比四组入口限制，不发送按键、不写游戏通过标记。它分别测试是否要求唯一相邻入口、是否只允许进入目标关，并输出状态数、耗时和通过模拟回放的路线。诊断中允许非唯一入口的结果仅供分析，连播始终要求唯一入口。

`solutions.py tas` 把最优解导出成 [WYXkk/Maxwell-s-TAS-demon](https://github.com/WYXkk/Maxwell-s-TAS-demon) 的脚本，放在 `solutions/tas/`。它会在规则模拟里回放一遍，每次有活塞额外动作就补一个 `p`，过关后补 `-`。脚本从关卡起点开始，所以要先手动进入关卡。用法：用 C++ 编译器编译那个项目的 `tas.cpp`，旁边放一个写着各按键等待时间的 `interval.txt`（格式见它的 README），运行后输入脚本路径，3 秒内切回游戏窗口；按住 `t` 可以中途停止。含进入关卡的解法里，`e` 的朝向还没核对过。

## GitHub 上的相关项目（2026-10 查询）

目前没有找到其他求解器，相关的项目有这些：

| 项目 | 内容 | 对本项目的价值 |
|---|---|---|
| [MatttNguyen/mpd-leditor](https://github.com/MatttNguyen/mpd-leditor) | 关卡编辑器（Godot），能读写 `.mxw` | 它的 `level_dat.gd` 让我们修正了 tag `05` 的长度，全部 1153 个关卡文件都能解析了 |
| [azaaz-1/CustomizableSokoban](https://github.com/azaaz-1/CustomizableSokoban) | Godot / C# 复刻，含活塞（`Piston.cs`）、热传导、推动规则 | 做 w4 活塞时可以参考它对活塞嵌套、粘性的处理 |
| [WYXkk/Maxwell-s-TAS-demon](https://github.com/WYXkk/Maxwell-s-TAS-demon) | TAS 工具：把 `wasd`/`e`/`q` 文本按时间间隔发给游戏 | 可以把求解器的解法直接导出成它的脚本，自动在游戏里回放验证 |
| [Jorrrmungandr/maxwells-puzzling-demon](https://github.com/Jorrrmungandr/maxwells-puzzling-demon) | Web 版复刻（TypeScript），实现了推动和冷热传导 | 参考价值有限 |
| [qiekn/maxwells-puzzling-demon](https://github.com/qiekn/maxwells-puzzling-demon) | Unity 复刻练习，已停更 | 参考价值有限 |

## 文档

- [docs/format.md](docs/format.md)：游戏数据格式、关卡树、内部 id
- [docs/rules.md](docs/rules.md)：规则模型（单关内、关卡之间）、游戏内实测纠正过的规则、待确认的假设
- [docs/search.md](docs/search.md)：A*、剪枝、引导式搜索、分阶段子目标、自动推导
- [docs/results.md](docs/results.md)：实测通过的解法、教程关、批量结果、字母关和 w3-H
