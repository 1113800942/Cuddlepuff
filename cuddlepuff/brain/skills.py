"""技能库（2026-12-15 用户定）：和 AI 聊天应用里装 skill 一样——每个技能一个文件夹，里面一份 SKILL.md（开头写 name、description）。
- 放在 AI 工作文件夹下的 skills\\<名字>\\；_backup\\ 放更新前的旧版和删掉的（可恢复）。
- 安装：一个文件夹、或 .zip / .skill 压缩包（里面 SKILL.md 在最外层或套一层文件夹都行）。同名已有＝更新：先把旧版移进 _backup 再装。
- 交给 AI：目录（名字、一句话说明、位置）总是给；勾上的技能，能读硬盘的 AI 只给位置让它自己读，只能聊文字的贴全文。
不用 Qt，不认识界面和设置；界面经组装处（__main__）调用这里。"""
import re, shutil, time, zipfile
from pathlib import Path

LIB = "skills"
BACKUP = "_backup"
FULL_TEXT_LIMIT = 60_000      # 贴给只能聊文字的 AI 时，一个技能最多贴这么多字（太长的截断并说明）


def lib_dir(workdir):
    d = Path(workdir) / LIB
    d.mkdir(parents=True, exist_ok=True)
    return d


def _meta(skill_md):
    """SKILL.md 开头的 name / description（--- 包着的那段）；没有就用文件夹名、正文第一句。"""
    txt = skill_md.read_text(encoding="utf-8", errors="replace")
    name, desc = skill_md.parent.name, ""
    m = re.match(r"\s*---\s*\n(.*?)\n---", txt, re.S)
    if m:
        for line in m.group(1).splitlines():
            k, _, v = line.partition(":")
            v = v.strip().strip('"').strip("'")
            if k.strip() == "name" and v:
                name = v
            elif k.strip() == "description" and v:
                desc = v
    if not desc:
        body = txt[m.end():] if m else txt
        desc = next((l.strip("# ").strip() for l in body.splitlines() if l.strip()), "")
    return name, desc[:300]


def list_skills(workdir):
    """[{name, description, path(SKILL.md 的完整路径), folder, updated(时间戳)}]，按名字排。"""
    out = []
    for d in sorted(lib_dir(workdir).iterdir()):
        f = d / "SKILL.md"
        if d.is_dir() and d.name != BACKUP and f.is_file():
            name, desc = _meta(f)
            out.append({"name": d.name, "title": name, "description": desc, "path": str(f), "folder": str(d),
                        "updated": max((p.stat().st_mtime for p in d.rglob("*") if p.is_file()), default=f.stat().st_mtime)})
    return out


def _find_root(folder):
    """装进来的东西里，SKILL.md 所在的那一层（最外层或套了一层、两层文件夹）。"""
    folder = Path(folder)
    if (folder / "SKILL.md").is_file():
        return folder
    hits = sorted(folder.rglob("SKILL.md"), key=lambda p: len(p.parts))
    return hits[0].parent if hits else None


def _safe_name(s):
    s = re.sub(r"[^\w.-]+", "-", s.strip(), flags=re.UNICODE).strip("-.")
    return s or "skill"


def inspect(src, workdir):
    """装之前先看一眼：返回 {name, title, description, exists, old_updated, new_updated}；不是技能返回 None。"""
    tmp, root = _unpack(src)
    try:
        if root is None:
            return None
        title, desc = _meta(root / "SKILL.md")
        name = _safe_name(root.name)                       # 文件夹名（压缩包最外层就是 SKILL.md 时＝压缩包名）
        old = lib_dir(workdir) / name
        return {"name": name, "title": title, "description": desc, "exists": old.is_dir(),
                "old_updated": max((p.stat().st_mtime for p in old.rglob("*") if p.is_file()), default=0) if old.is_dir() else 0,
                "new_updated": max((p.stat().st_mtime for p in root.rglob("*") if p.is_file()), default=0)}
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)


def install(src, workdir):
    """装一个技能（文件夹或 .zip/.skill）。同名已有：旧版先移进 _backup。返回装好的名字；不是技能返回空。"""
    info = inspect(src, workdir)
    if info is None:
        return ""
    tmp, root = _unpack(src)
    try:
        dst = lib_dir(workdir) / info["name"]
        if dst.exists():
            _to_backup(dst, workdir, "old")
        shutil.copytree(root, dst)
        return info["name"]
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)


def delete(name, workdir):
    """删掉＝移进 _backup（想要回来可以从那里拷回去）。"""
    d = lib_dir(workdir) / name
    if d.is_dir() and name != BACKUP:
        _to_backup(d, workdir, "deleted")
        return True
    return False


def _to_backup(d, workdir, why):
    b = lib_dir(workdir) / BACKUP
    b.mkdir(exist_ok=True)
    shutil.move(str(d), str(b / f"{d.name}_{why}_{time.strftime('%Y%m%d_%H%M%S')}"))


def _unpack(src):
    """返回 (临时文件夹或 None, SKILL.md 所在层或 None)。"""
    src = Path(src)
    if src.is_dir():
        return None, _find_root(src)
    if src.suffix.lower() in (".zip", ".skill") and zipfile.is_zipfile(src):
        import tempfile
        tmp = Path(tempfile.mkdtemp(prefix="cuddlepuff_skill_"))
        with zipfile.ZipFile(src) as z:
            for m in z.namelist():                         # 不许解到外面去（../）
                if m.startswith("/") or ".." in Path(m).parts:
                    shutil.rmtree(tmp, ignore_errors=True)
                    return None, None
            z.extractall(tmp)
        root = _find_root(tmp)
        if root is not None and root == tmp:               # SKILL.md 在压缩包最外层：用压缩包的名字当文件夹名
            named = tmp / _safe_name(src.stem)
            named.mkdir()
            for p in list(tmp.iterdir()):
                if p != named:
                    shutil.move(str(p), str(named / p.name))
            root = named
        return tmp, root
    return None, None


def prompt_text(workdir, on, can_read_disk, already=(), first=True, t=None):
    """交给 AI 的技能说明。on：勾上的技能名；already：这个 AI 已经拿到过的勾选技能（不再重复给）；first：它第一次进这段对话（给整个目录）。
    返回 (文字, 这次给了的勾选技能名列表)。技能库是空的返回 ("", [])。
    t：取当前语言文字的函数（brain 传 i18n.t 进来，这里不认识 i18n 以外的东西）。"""
    skills = list_skills(workdir)
    if not skills:
        return "", []
    names = {s["name"] for s in skills}
    new_on = [n for n in on if n in names and n not in already]
    parts = []
    if first:                                              # 第一次进这段对话：整个目录
        lines = [f"- {s['name']}: {s['description']}  ({s['path']})" for s in skills]
        parts.append(t("brain.skills_index", folder=str(lib_dir(workdir))) + "\n" + "\n".join(lines))
    if new_on:
        if can_read_disk:
            where = {s["name"]: s["path"] for s in skills}    # 连路径一起给：有的 AI 会拿名字去问自带的技能工具，那里没有
            parts.append(t("brain.skills_on_read", names="".join(f"\n- {n}: {where[n]}" for n in new_on)))
        else:
            blocks = []
            for n in new_on:
                txt = (lib_dir(workdir) / n / "SKILL.md").read_text(encoding="utf-8", errors="replace")
                if len(txt) > FULL_TEXT_LIMIT:
                    txt = txt[:FULL_TEXT_LIMIT] + "\n" + t("brain.skills_cut")
                blocks.append(f"===== {n} =====\n{txt}")
            parts.append(t("brain.skills_on_full", names=", ".join(new_on)) + "\n\n" + "\n\n".join(blocks))
    return "\n\n".join(parts), new_on
