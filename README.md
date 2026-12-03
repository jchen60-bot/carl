# 透明骨骼精灵少女 · Blender 角色模型

一个用 Python 脚本在 Blender 里程序化生成的风格化角色：半透明的粉紫色玻璃身体，里面是发光的奶黄色骨骼，胸口有一颗发光的心形光球，配深棕紫色大波浪长发。模型已绑定骨骼，带手脚 IK 控制器和一段待机漂浮动画。

![三视图渲染](character/renders/turnaround_sheet.png)

| 脸部特写 | 绑定测试姿势（IK 控制器摆出） |
|---|---|
| ![脸部](character/renders/face.png) | ![测试姿势](character/renders/pose_test_sheet.png) |

## 文件

| 路径 | 内容 |
|---|---|
| `character/spirit_girl_rigged.blend` | **绑定好的 Blender 文件**：骨架、蒙皮、IK 控制器、待机动画 |
| `character/spirit_girl_rigged.glb` | 绑定版 glTF，带骨骼和动画，可导入 Unity / Unreal / Godot / three.js |
| `character/spirit_girl.blend` / `.glb` | 未绑定的静态模型 |
| `character/build_character.py` | 建模脚本：生成身体、骨骼、头发、脸、材质、相机，并渲染预览图 |
| `character/rig_character.py` | 绑定脚本：骨架、权重、IK 控制器、动画、测试姿势渲染 |
| `character/ref/` | 设计参考图（AI 生成的三视图；`spirit_turnaround_v1.png` 是最终采用的版本） |
| `character/renders/` | 渲染图：正 / 侧 / 背 / 四分之三视角、脸部特写、绑定测试姿势 |

## 模型结构

| 对象 | 说明 |
|---|---|
| `Body` | 玻璃身体。中间透、边缘实；头部基本不透明，略带一点透明感 |
| `Skeleton` | 发光骨骼：锁骨、肋骨、胸骨、脊柱、骨盆、四肢长骨、手指和脚趾骨 |
| `HeartOrb` | 胸腔中央的发光光球 |
| `Hair_Base` / `Hair_Locks` | 头皮 + 47 绺波浪发带，末端卷曲；发根深、发梢浅，带发丝纹理 |
| `Face_Features` | 闭眼睫毛、眉毛、微笑、腮红、脸颊菱形亮点 |

尺寸：身高 1.6 m，单位为米，角色面朝 -Y，Z 轴向上，+X 是角色的左侧。

## 骨骼绑定

- **骨架 `SpiritGirl_Rig`**：75 根形变骨骼 + 8 个控制器
  - 躯干：Hips、Spine、Spine1、Chest、Neck、Head
  - 手臂：Shoulder、UpperArm、ForeArm、Hand，每根手指 2 节（Thumb / Index / Middle / Ring / Pinky）
  - 腿：Thigh、Shin、Foot、Toe
  - 头发：8 条骨骼链 × 4 节（`Hair0_1` … `Hair7_4`）
  - 左右用 `.L` / `.R` 区分，支持镜像
- **蒙皮**：身体用 Blender 自动权重（bone heat）；发光骨骼复制皮肤权重，动起来不会穿出身体；每绺头发整体跟一组骨骼链，不会撕裂。

### IK 控制器

| 控制器 | 视口形状 | 作用 |
|---|---|---|
| `IK_Hand.L` / `.R` | 圆环 | 拖动 = 整条手臂跟随；旋转 = 手腕跟随 |
| `IK_Foot.L` / `.R` | 方框 | 拖动 = 整条腿跟随；旋转 = 脚跟随 |
| `Pole_Elbow.L` / `.R` | 菱形（手肘后方） | 控制手肘朝向 |
| `Pole_Knee.L` / `.R` | 菱形（膝盖前方） | 控制膝盖朝向 |

- **IK / FK 切换**：选中手或脚的控制器，在 N 面板 → Item 里改自定义属性 `ik_fk`：`1` = IK，`0` = FK（直接旋转骨骼）。
- **骨骼集合**：`IK Controls`、`Body`、`Fingers`、`Hair`，可分别显示或隐藏。

### 动画

`Idle_Float`：96 帧（24 fps，4 秒）。身体上下漂浮，头和身体轻微晃动，手脚通过 IK 控制器小幅摆动，头发呈波浪状飘动。

## 重新生成

需要 Blender 5.x，或者 PyPI 上的 `bpy` 模块（Python 3.13）：

```bash
pip install bpy==5.3.0
```

```bash
cd character
```

```bash
python build_character.py
```

```bash
python rig_character.py
```

`build_character.py` 生成 `spirit_girl.blend` / `.glb` 并渲染 `renders/` 里的视图；`rig_character.py` 读取 `spirit_girl.blend`，生成绑定版并渲染测试姿势。两个脚本都可以加 `--no-render` 跳过渲染。在 Blender 里也可以这样跑：

```bash
blender -b -P build_character.py
```

可以调整的地方都在脚本里，例如：

- 身体比例：`build_character.py` 里的 `torso`、`leg` 表
- 发际线：`hairline()`
- 脸部透明度：`HEAD_OPACITY`
- 颜色：各个 `make_mat` / `make_hair_mat` 调用

改了建模脚本里的关节位置时，要同步修改 `rig_character.py` 开头的同名常量。

## 已知限制

- 没有表情绑定：眼睛和嘴是画在脸上的线条，不能眨眼或张嘴。
- 导出 GLB 时：
  - 每个顶点最多保留 4 根骨骼的影响；
  - 身体换成均匀透明（Blender 里那种按视角变化的透明度带不过去）；
  - IK 效果会烘焙进动画，控制器本身不导出。
- 待机动画和 GLB 导入效果尚未做渲染或导入检查。
- 渲染用的是 Cycles CPU，带少量降噪；Bloom 光晕在合成器里完成。
