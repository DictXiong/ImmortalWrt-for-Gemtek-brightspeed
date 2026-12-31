# XR1710G、W1700K 与 W1701K Full 固件发布

当前仅维护 Full 固件，后续开发主线为 `master`。上游更新及通用修复合入 `master`；`dicttech/xr1710g-ap` 维护分支、已提交 PR 的分支、历史 Fixes 分支和已有发布保持原样。Fixes 不再新增构建或发布，重现历史产物时使用对应旧标签的工具。

## 固定输入与角色

每个 Release 从同一个固定 Full 提交为 XR1710G、W1700K 和 W1701K 各构建两种默认角色。

| 角色 | 初始网络 |
| --- | --- |
| `gateway` | WAN 为 DHCP 客户端，LAN `192.168.1.1` 提供 DHCP／NAT |
| `ap` | 所有电口合入 LAN 网桥，自身为 DHCP 客户端，不提供 DHCP／RA 服务 |

成品的 fwtool 元数据 `firmware_variant` 对应初始角色，`gateway` 写入 `router`，`ap` 写入 `ap`。构建时核对镜像标记、根文件系统默认角色和实际软件包清单，配对时再次核对审计记录。文件名仍使用 `gateway` 和 `ap`。

正式版采用 XR1710G `legacy`，W1700K 和 W1701K 均采用各自的 `ubi` 目标。手动构建可以为 XR1710G 选择 `ubi`。分区布局必须匹配设备现状。升级保留 U-Boot、分区布局、校准数据和既有网络设置。默认角色适用于清空配置后的首次启动。

`configs/xr1710g-release.json` 使用 schema 3，保存 `version` 与固定的 `upstream_base`。当前干净提交同时是发布控制器和两种角色的唯一源码；控制器校验上游基线已合入，拒绝脏源码及 `files/` overlay。正式版本与标签均使用北京时间的八位发布日期 `YYYYMMDD`。固件显示名还带源码短哈希。历史发布保留原有标签和附件名。

两种角色保持相同驱动、软件包清单和 feed 版本。`configs/dicttech-feeds.conf` 固定 feed 提交，`configs/wrtix-source.json` 和 `configs/wrtmesh-source.json` 固定两个独立仓库的提交和 Git archive 哈希。本地构建可通过 `WRTIX_SOURCE` 和 `WRTMESH_SOURCE` 指向匹配的干净 checkout。GitHub Actions 默认从 `DictXiong/wrtix` 获取；`wrtix_repository` 输入优先于 `WRTIX_REPOSITORY` 仓库变量，覆盖仓库仍须满足同一提交和哈希。wrtmesh 从 `DictXiong/wrtmesh` 获取。

## 本地构建与发布校验

### 本机 Docker 编译与工具链缓存

在固件仓库中运行 `scripts/dicttech/build-local.py`。脚本只读取指定提交（默认 `HEAD`），不会编入未提交的修改。构建前确认本机有可信的 Linux x86-64 构建镜像和对应的依赖仓库。默认使用同级 `wrtix`、`wrtmesh`，也可设置 `WRTIX_SOURCE`、`WRTMESH_SOURCE`，两个仓库中都要有锁定提交。

```sh
# 六套固件，首次允许取回缺失的固定 feed 和源码包
python3 scripts/dicttech/build-local.py

# 源码包和 feed 齐全后可禁网，单独构建指定机型和角色
python3 scripts/dicttech/build-local.py --offline --variant w1700k-ap --jobs 14

# 指定已提交版本，最多同时编译两套，每套 10 个任务
python3 scripts/dicttech/build-local.py --revision HEAD --parallel 2 --jobs 10
```

- 宿主机需要 Python 3.11+（含 `tarfile.data_filter`）、Git、curl、GNU tar、zstd、sha256sum 和本机 Docker。默认镜像名为 `xr1710g-build-env:20261030`，可用 `--image` 指定本机镜像。镜像内使用 root 和 Bash，需具备 Ubuntu 24.04 构建依赖，见 [Actions 的 Install build tools](../.github/workflows/xr1710g-release.yml)。脚本不自动拉取镜像。只对受信任的提交运行。
- 默认缓存根目录为 `/cache/xr1710g/local-build`，可用 `--cache` 指向源码树外专用的 0700 目录。一个目录同时只允许一轮编译。首次工具链构建用 `--tool-jobs 18`，默认最多四套并发、每套 `--jobs 7`。根据可用 CPU、内存及磁盘调整并发。容器内固定工作目录为 `/build/source`。
- `feeds/` 保存固定 Git 对象，`downloads/` 保存下载文件。`llvm/` 按 SHA-256 缓存预编译包。`toolchains/` 只打包独立引导构建安装到 `staging_dir/host` 和 `staging_dir/toolchain-*` 的主机工具、交叉编译器和库。源码构建的 LLVM 随工具链缓存，使用预编译包时则独立安装并将其哈希计入缓存键。镜像 ID、编译脚本与工具源码、生成 Linux 头文件所需的内核版本和通用补丁、有效配置参与缓存键。仅忽略版本标识、角色、设备、三款机型的 PHY 选项和 W1700K 的 GPS、蓝牙采集包及其运行依赖。缓存命中时校验输入和归档 SHA-256，恢复对应源码时间戳，试编 BPF 和 AArch64 程序。缓存损坏会终止本轮，可另选空缓存目录重建。
- 各变体分别使用 `release.py prepare` 和 `build`，独立生成签名密钥、内核、目标软件包和镜像。每套只使用其对应的 APK。完整六套还会执行 `assemble` 和校验清单复核。该入口不执行额外的 CI 浏览器、网络源码和 QEMU 回归，也不会刷机、上传或发布。
- 每轮输出在 `runs/<运行 ID>/`。查看 `run.json`、`times.jsonl` 和 `logs/` 核对输入、各阶段时间及错误。单套产物在 `artifacts/<机型>-<角色>/`，六套汇总在 `pair/`，其中 `sha256sums` 应有 25 项（每套 4 项及一份 `release-pair.json`）。成功时清理临时源码、编译目录和签名私钥。失败保留 `work/` 供排查，该目录可能含私钥，不要复制到公开位置。

### LLVM 预编译工具包

Linux x86-64 的日常固件 CI 和本地 Docker 构建共用 [LLVM 锁定文件](../configs/llvm-bpf.json)。它由独立的 [LLVM for BPF](../.github/workflows/llvm-bpf.yml) 生成，固定仓库、标签、提交、构建运行、LLVM 版本、上游源码包、构建规则、归档大小和 SHA-256，以及安装后的文件摘要。下载地址按锁定标签和文件名构造，构建不查询 Latest。

| 本地 `--llvm` / Actions 手动输入 `llvm` | 行为 |
| --- | --- |
| `auto`（默认） | 主机、版本和构建规则匹配时复用固定归档。缺少锁定文件、规则不匹配或离线无归档时使用源码。 |
| `prebuilt` | 要求匹配的预编译包。离线时也必须已缓存。 |
| `source` | 不下载工具包，使用 OpenWrt 源码路径。仍可命中本地相同输入的源码工具链缓存。 |

下载失败、摘要不符、解压路径异常或 BPF 试编失败都终止本次构建。检查原因后可显式选 `source`。在新的构建目录运行底层 `release.py prepare` / `build` 默认仍从源码构建。预编译包通过原生 `llvm-bpf/.llvm-version` 参与 `make defconfig`，不修改目标软件包或驱动开关。构建检查 LLVM 选择、文件及 eBPF 生成流程，配套归档的 `audit/*.llvm.audit.json` 记录实际来源。含锁定文件的提交在配对时要求六套审计齐全、来源一致，并核对预编译包与该提交的锁定文件完全一致。

#### 升级 LLVM

1. 检查 `tools/llvm-bpf/Makefile` 中的版本和源码哈希，以及仓库补丁。为审查过的提交推送独立的 `llvm-bpf-<版本>-r<正整数>` 标签。同版重建递增修订号，保留历史标签和附件。普通分支推送和固件日期标签不会触发此工作流。
2. 工作流只构建主机工具，使用 OpenWrt 的 `tools/llvm-bpf/compile` 和 `target/llvm-bpf/compile`。重定位后试编 BPF，生成构建证明，发布为 `--prerelease --latest=false`。发布任务使用受限的 GitHub Actions 权限，无需固件发布密钥。
3. 在可信的本地仓库核对新标签、提交和运行，下载到新的临时目录。下例中的 `repo`、`tag`、`sha` 和 `dir` 分别是已确认的仓库、工具标签、完整提交和临时目录。对照原始构建记录，确认 Latest 仍指向正式固件。先验证来源，再更新锁定文件。

```sh
set -eu
gh release download "$tag" -R "$repo" --dir "$dir"
for asset in "$dir"/llvm-bpf-*.tar.zst "$dir/llvm-bpf.json" "$dir/sha256sums" "$dir/LICENSE.TXT"; do
  gh attestation verify "$asset" -R "$repo" --deny-self-hosted-runners \
    --signer-workflow "$repo/.github/workflows/llvm-bpf.yml" \
    --source-ref "refs/tags/$tag" --source-digest "$sha"
done
(cd "$dir" && sha256sum --strict -c sha256sums)
jq -e --arg repo "$repo" --arg tag "$tag" --arg sha "$sha" \
  '.repository == $repo and .tag == $tag and .commit == $sha' "$dir/llvm-bpf.json"
cp "$dir/llvm-bpf.json" configs/llvm-bpf.json
```

将锁定文件纳入待验证的提交，再验证 `--llvm prebuilt` 与源码构建路径。工具包是构建主机用的程序，固件发布仍按下文的六套配对和日期标签流程执行。

### 逐套构建与配对

先提交已审查的源码，再从维护线运行：

```sh
python3 scripts/dicttech/release.py plan
for device in xr1710g w1700k w1701k; do
  for role in gateway ap; do
    directory="/tmp/gemtek-release-$device-$role"
    python3 scripts/dicttech/release.py prepare --device "$device" --role "$role" \
      --directory "$directory"
    python3 scripts/dicttech/release.py build --directory "$directory" --jobs 4
  done
done
```

每个角色使用独立构建目录。签名私钥由各自构建环境持有。`build --prepare-only` 只安装 feed 并生成配置，不编译镜像。Kconfig 循环依赖会使准备失败；并行编译失败时串行重试并保留错误。完成后检查 FIT／分区布局、rootfs、模块 ABI、APK 签名及软件包清单。

将六个构建的 `public/` 放在同一个输入目录下汇总。

```sh
python3 scripts/dicttech/release.py assemble --inputs /path/to/role-artifacts \
  --output /tmp/xr-release-pair
python3 scripts/dicttech/release.py notes --pair /tmp/xr-release-pair/release-pair.json \
  --output /tmp/xr-release-notes.md
```

汇总要求三个机型的两种角色全部齐全，六份产物使用相同源码、锁定 feed 和 wrtix／wrtmesh 输入。同一机型的两种角色使用相同布局、软件包清单和版本，构建配置仅允许角色开关不同。同一角色的跨机型清单仅允许 PHY 软件包、内核 ABI 标识和 W1700K 的 GPS 与蓝牙采集相关包存在差异。W1700K 必须包含 `gpsd`、`gpsd-utils`、`luci-app-gps`、`luci-i18n-gps-zh-cn`、`ucode-mod-socket` 和 `libusb-1.0-0`。蓝牙采集还要求 `ble-gateway`、`luci-app-ble-gateway`、`luci-i18n-ble-gateway-zh-cn`、`libmosquitto-ssl` 和 `libcares`。离线构建需要提前缓存锁定版本的 Mosquitto、c-ares 和 cJSON 源码。汇总时检查各镜像的板型、分区布局、实际角色、校验值和归档成员。若给 XR1710G 构建了 UBI 版，汇总时指定 `--xr1710g-layout ubi`。

附件前缀为 `immortalwrt-{device}-{role}-{layout}-{YYYYMMDD}-{commit}`。各组合提供 ITB、配套固件／APK 归档、精确源码及来源 JSON。`source.json` 和 `release-pair.json` 使用 schema 6，记录 `device`、`role`、分区布局和固定构建输入。镜像、软件包和内核模块按机型及构建配套使用。GitHub 自动源码包对应主标签。

## CI 与发布

**Build ImmortalWrt for XR1710G, W1700K and W1701K**（`xr1710g-release.yml`）固定一次源码提交，在六个隔离 job 中按机型和角色构建。所有产物通过检查后才汇总 Release 附件。源码、ARM 程序和浏览器检查均由此工作流完成。

推送 `master` 会构建三机型的六份候选。手动运行可选择 XR1710G 布局，新推送不会取消显式调度的发布。正式发布使用 `master` 上经验证的同一个提交创建日期标签。`release_tag` 留空只生成候选，填写日期可为当前远端 `master` 生成包含六份固件的草稿。重新构建的附件应按自身哈希另做验收。

自动创建草稿需要仓库 Secret `RELEASE_TOKEN`，具有本仓库的 Contents／Workflows 写权限；不使用默认 `GITHUB_TOKEN` 代替。无需创建草稿时保持标签为空。此设置不影响无发布权限的候选构建。

源码、镜像、模拟和实际设备验收必须区分。新 AP 默认角色的真实首次启动、DHCP 供址、管理接入与 wrtix 初始化，只有完成对应实机测试后才能声称通过；已有网关角色或保留配置升级的结果不能替代它。无线、漫游及卸载下访客隔离等结论也只覆盖实际测试场景。

离线回归与 ARM rootfs 验证入口：

```sh
sudo bash scripts/dicttech/check-regressions.sh host
sudo bash scripts/dicttech/check-regressions.sh rootfs /path/to/root-airoha /tmp/xr-target-reports
# 已安装 Playwright 和 Chromium 时，在无网络的模拟环境测试两款主题的 LED 开关
node scripts/dicttech/tests/ui/led-control.cjs /path/to/root-airoha
```

## 固件构建时间

概览的“固件构建时间”来自镜像内普通静态资源 `firmware-build-time.json`，记录本次 rootfs 镜像打包起点的 UTC Unix 秒，按浏览器本地时区显示。它不是源码提交日期、每个软件包的编译时间或全部制品完成时刻。每次实际重新生成 rootfs 时更新；旧镜像资源缺失或无效时显示未知，不猜值回填。标准 `OPENWRT_BUILD_DATE`、`release.builddate` 与 `SOURCE_DATE_EPOCH` 保持原语义及格式。
