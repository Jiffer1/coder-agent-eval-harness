"""本机模式的执行环境：试验目录就是环境的根。

上层模块只面对 ``Environment`` 契约，不知道代码跑在本机的哪个目录里。
"""

import os
import shutil
from collections.abc import Mapping, Sequence
from pathlib import Path

from trackday.environment.contract import (
    Environment,
    EnvironmentError,
    EnvironmentInfo,
    EnvPath,
    ExecResult,
)
from trackday.environment.process import Tree, run_process
from trackday.environment.python import Venv, ensure_venv, find_python
from trackday.environment.rewrite import PathMap, check_trial_dir
from trackday.environment.shell import find_shell
from trackday.tasks.model import LocalProfile

_NEW, _STARTED, _STOPPED = "new", "started", "stopped"


def open_local(
    trial_dir: Path, profile: LocalProfile, *, cache_dir: Path | None = None
) -> Environment:
    """建一个本机模式的环境。返回的对象要先 ``start()`` 才能用。"""
    return LocalEnvironment(trial_dir, profile, cache_dir=cache_dir)


class LocalEnvironment:
    """在宿主机上直接跑代码的环境。没有隔离，也不限制资源。"""

    def __init__(
        self, trial_dir: Path, profile: LocalProfile, *, cache_dir: Path | None = None
    ) -> None:
        if profile.runtime != "python":
            raise EnvironmentError(
                f"本机模式目前只支持 python，档位写的是 {profile.runtime!r}", field="runtime"
            )
        self._root = check_trial_dir(Path(trial_dir))
        self._profile = profile
        self._cache_dir = cache_dir
        self._state = _NEW
        self._paths: PathMap | None = None
        self._venv: Venv | None = None
        self._shell: Path | None = None
        self._info: EnvironmentInfo | None = None
        self._trees: list[Tree] = []

    @property
    def info(self) -> EnvironmentInfo:
        self._require_started()
        return self._info

    def start(self) -> None:
        if self._state == _STOPPED:
            raise EnvironmentError("环境已经 stop() 了，不能再 start()", path=self._root)
        if self._state == _STARTED:
            return
        self._prepare_trial_dir()
        self._shell = find_shell()
        self._venv = ensure_venv(
            self._profile, find_python(self._profile.python), cache_dir=self._cache_dir
        )
        self._paths = PathMap(
            self._root,
            (
                self._profile.workspace_path,
                self._profile.tests_path,
                self._profile.verifier_logs_path,
            ),
        )
        for declared in (self._profile.workspace_path, self._profile.verifier_logs_path):
            self._paths.host_path(EnvPath(declared)).mkdir(parents=True, exist_ok=True)
        self._info = EnvironmentInfo(
            mode="local",
            shell=str(self._shell),
            python=".".join(map(str, self._venv.version)),
            python_path=str(self._venv.interpreter),
            venv_path=str(self._venv.path),
            packages=dict(self._venv.packages),
        )
        self._state = _STARTED

    def stop(self) -> None:
        if self._state == _STOPPED:
            return
        for tree in self._trees:
            tree.kill()
        self._trees.clear()
        self._state = _STOPPED

    def upload_dir(self, host_dir: Path, env_path: EnvPath) -> None:
        self._require_started()
        self._paths.copy_tree(Path(host_dir), env_path)

    def download_dir(self, env_path: EnvPath, host_dir: Path) -> None:
        self._require_started()
        source = self._paths.host_path(env_path)
        if not source.is_dir():
            raise EnvironmentError("环境里没有这个目录", field=env_path)
        shutil.copytree(source, Path(host_dir), dirs_exist_ok=True)

    def localize(self, text: str) -> str:
        self._require_started()
        return self._paths.rewrite(text)

    def exec(
        self,
        argv: Sequence[str],
        *,
        cwd: EnvPath,
        timeout: float,
        env: Mapping[str, str] | None = None,
        stdin: str | None = None,
        stdout: Path | None = None,
        stderr: Path | None = None,
    ) -> ExecResult:
        self._require_started()
        working_dir = self._paths.host_path(cwd)
        if not working_dir.is_dir():
            raise EnvironmentError("环境里没有这个工作目录", field=cwd)
        result, tree = run_process(
            argv,
            cwd=working_dir,
            env=self._child_environment(env),
            stdin=stdin,
            stdout=stdout,
            stderr=stderr,
            timeout=timeout,
        )
        if tree is not None:
            # 留到 stop() 再终止：agent 起的后台服务在判定阶段还要用
            self._trees.append(tree)
        return result

    def run_script(
        self,
        script: EnvPath,
        *,
        timeout: float,
        env: Mapping[str, str] | None = None,
        stdout: Path | None = None,
        stderr: Path | None = None,
    ) -> ExecResult:
        self._require_started()
        script_path = self._paths.host_path(script)
        if not script_path.is_file():
            raise EnvironmentError("环境里没有这个脚本", field=script)
        # 工作目录取档位的 workspace_path，对应镜像里的 WORKDIR
        return self.exec(
            [str(self._shell), "--noprofile", "--norc", script_path.as_posix()],
            cwd=EnvPath(self._profile.workspace_path),
            timeout=timeout,
            env=env,
            stdout=stdout,
            stderr=stderr,
        )

    def _prepare_trial_dir(self) -> None:
        if self._root.exists() and not self._root.is_dir():
            raise EnvironmentError("试验目录的位置上有一个文件，不是目录", path=self._root)
        if self._root.exists() and any(self._root.iterdir()):
            raise EnvironmentError("试验目录里已经有东西，请换一个空目录", path=self._root)
        self._root.mkdir(parents=True, exist_ok=True)

    def _require_started(self) -> None:
        if self._state == _NEW:
            raise EnvironmentError("环境还没有 start()", path=self._root)
        if self._state == _STOPPED:
            raise EnvironmentError("环境已经 stop() 了，不能再使用", path=self._root)

    def _child_environment(self, extra: Mapping[str, str] | None = None) -> dict[str, str]:
        """子进程的环境变量：宿主机的，加上 UTF-8 模式，PATH 最前面是 venv 的可执行目录。"""
        env = dict(os.environ)
        env["PYTHONUTF8"] = "1"
        env["PATH"] = str(self._venv.bin_dir) + os.pathsep + env.get("PATH", "")
        if extra:
            env.update(extra)
        return env
