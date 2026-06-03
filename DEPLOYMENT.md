# H3C Config Helper Skill - 部署指南

> Auto Code Web 后端集成方需要做的所有事情都在这里。

## 一、部署目标

把 Skill 部署到 **Auto Code 后端服务器**，安装路径必须是：

```
~/.codeflicker/remote-skills/h3c-config-helper/
```

（不是必须放 `~/`，但路径必须固定，后端调用代码会指向它）

## 二、部署方式（三选一）

### 方式 A：tar 包上传（推荐，离线友好）

**开发机（已构建语料）侧打包**：

```bash
cd ~/.codeflicker/remote-skills/
tar czf h3c-config-helper-$(date +%Y%m%d).tgz \
    --exclude='h3c-config-helper/.venv' \
    --exclude='h3c-config-helper/__pycache__' \
    --exclude='h3c-config-helper/**/__pycache__' \
    --exclude='h3c-config-helper/.DS_Store' \
    h3c-config-helper/
ls -lh h3c-config-helper-*.tgz   # ~ 1.5 MB
```

> 不打包 `.venv` 是因为：
> 1. `.venv` 体积大（~140MB）
> 2. macOS / Linux 二进制不兼容
> 3. shebang 路径硬编码到开发机，跨机不可用
>
> 目标机会用 `install.sh` 重建 venv。

**目标机解包 + 安装**：

```bash
mkdir -p ~/.codeflicker/remote-skills
cd ~/.codeflicker/remote-skills
tar xzf /path/to/h3c-config-helper-YYYYMMDD.tgz
cd h3c-config-helper
chmod +x install.sh
./install.sh
```

`install.sh` 会自动：
1. 检查 Python ≥ 3.9
2. 创建 `.venv` 并安装 `requirements.txt`
3. 检查 `index/.../index.json` 是否存在；不在就用本地 corpus 重建；corpus 也没有就联网抓取
4. 跑一次烟雾测试，确认 `query` 能返回 `vlan` 命令

### 方式 B：git 仓库 clone

如果公司有内网 git 仓库（GitLab / Gitea），最适合长期维护：

```bash
# 开发机：把 skill 推到一个新仓库
cd ~/.codeflicker/remote-skills/h3c-config-helper
git init
echo -e ".venv/\n__pycache__/\n.DS_Store" > .gitignore
git add . && git commit -m "init: h3c-config-helper skill"
git remote add origin git@gitlab.intra:network-ops/h3c-config-helper.git
git push -u origin main

# 目标机：clone + install
mkdir -p ~/.codeflicker/remote-skills && cd ~/.codeflicker/remote-skills
git clone git@gitlab.intra:network-ops/h3c-config-helper.git
cd h3c-config-helper && ./install.sh
```

后续语料更新 = 提交一次 git，目标机 `git pull && python scripts/build_index.py`。

### 方式 C：scp 远程拷贝

```bash
# 在开发机执行
scp -r ~/.codeflicker/remote-skills/h3c-config-helper \
    --exclude '.venv' --exclude '__pycache__' \
    user@autocode-host:~/.codeflicker/remote-skills/

# 目标机
ssh user@autocode-host
cd ~/.codeflicker/remote-skills/h3c-config-helper && ./install.sh
```

⚠️ 标准 `scp` 不支持 `--exclude`，建议用 rsync：

```bash
rsync -av --exclude='.venv' --exclude='__pycache__' --exclude='*.pyc' \
    ~/.codeflicker/remote-skills/h3c-config-helper/ \
    user@autocode-host:~/.codeflicker/remote-skills/h3c-config-helper/
```

## 三、目标机环境要求

| 项 | 要求 |
|---|---|
| OS | Linux（CentOS 7+ / Ubuntu 18+）或 macOS |
| Python | ≥ 3.9 |
| pip 网络 | 能访问 PyPI 或公司内网 pip 源 |
| 磁盘 | ~ 200 MB（venv 140MB + 代码/数据 < 5MB） |
| 用户权限 | 当前用户对 `~/.codeflicker/` 有写权限 |

## 四、目标机内网 pip 源（可选）

如果 PyPI 不通，在 `install.sh` 之前配置：

```bash
mkdir -p ~/.pip
cat > ~/.pip/pip.conf <<EOF
[global]
index-url = https://pypi.tuna.tsinghua.edu.cn/simple
trusted-host = pypi.tuna.tsinghua.edu.cn
EOF
```

或快手内网 pip 源（自行替换）：
```ini
[global]
index-url = http://pypi.corp.kuaishou.com/simple
trusted-host = pypi.corp.kuaishou.com
```

## 五、部署完成后的自检

```bash
cd ~/.codeflicker/remote-skills/h3c-config-helper

# 1. 路径检查
test -x .venv/bin/python && echo "venv OK"
test -f index/H3C/S6520X-EI_S5560X-EI/R6636/index.json && echo "index OK"

# 2. 功能测试
.venv/bin/python scripts/fetch_config.py query \
    --model S5560X-EI --version R6636 --intent "新建VLAN" --limit 2

# 期望：返回 JSON，第一条 command_name = "vlan"
```

## 六、Auto Code 后端集成清单（部署成功后才有意义）

- [ ] 后端机器路径 `~/.codeflicker/remote-skills/h3c-config-helper/` 存在
- [ ] `.venv/bin/python --version` 输出 `Python 3.9+`
- [ ] `index/H3C/S6520X-EI_S5560X-EI/R6636/index.json` 存在且 ≥ 50 条命令
- [ ] 烟雾测试 `query --intent "新建VLAN"` 返回 `vlan` 命令
- [ ] 后端服务进程对该目录有读权限
- [ ] 后端服务进程有 `subprocess` 调用权限（默认就有，除非沙箱里 deny）

完成上面 6 点之后，Auto Code 后端通过 subprocess 调用即可，封装代码见 `README.md` 第三节。
