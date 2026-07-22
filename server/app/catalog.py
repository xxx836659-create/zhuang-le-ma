from __future__ import annotations

from typing import Any


SOFTWARE_CATALOG: list[dict[str, Any]] = [
    {"id": "mysql", "name": "MySQL", "aliases": ["mysql", "关系型数据库"], "category": "数据库", "source": "github", "repo": "mysql/mysql-server", "versions": ["8.4.5", "8.0.42"], "package": {"windows": "Oracle.MySQL", "macos": "mysql", "linux": "mysql-server"}, "install_directory": {"windows": {"kind": "msi_property", "property": "INSTALLDIR", "verify_relative_paths": ["bin\\mysqld.exe"]}}},
    {"id": "nodejs", "name": "Node.js", "aliases": ["node", "node.js", "nodejs"], "category": "运行时", "source": "node", "versions": ["24.4.1", "22.17.1", "20.19.4"], "package": {"windows": "OpenJS.NodeJS", "macos": "node", "linux": "nodejs"}},
    {"id": "python", "name": "Python", "aliases": ["python", "py"], "category": "编程语言", "source": "pypi-runtime", "versions": ["3.13.5", "3.12.11", "3.11.13"], "package": {"windows": "Python.Python.3.13", "macos": "python@3.13", "linux": "python3"}},
    {"id": "java", "name": "Java (Temurin JDK)", "aliases": ["java", "jdk", "temurin"], "category": "编程语言", "source": "github", "repo": "adoptium/temurin21-binaries", "versions": ["21.0.7", "17.0.15", "11.0.27"], "package": {"windows": "EclipseAdoptium.Temurin.21.JDK", "macos": "--cask temurin@21", "linux": "openjdk-21-jdk"}},
    {"id": "git", "name": "Git", "aliases": ["git"], "category": "开发工具", "source": "github", "repo": "git-for-windows/git", "versions": ["2.50.1", "2.49.0"], "package": {"windows": "Git.Git", "macos": "git", "linux": "git"}},
    {"id": "maven", "name": "Apache Maven", "aliases": ["maven", "mvn"], "category": "构建工具", "source": "maven", "version_name": "org.apache.maven:apache-maven", "versions": ["3.9.11", "3.9.10"], "package": {"windows": "Apache.Maven", "macos": "maven", "linux": "maven"}},
    {"id": "redis", "name": "Redis", "aliases": ["redis"], "category": "数据库", "source": "github", "repo": "redis/redis", "versions": ["8.0.3", "7.4.5"], "package": {"windows": "Memurai.MemuraiDeveloper", "macos": "redis", "linux": "redis-server"}},
    {"id": "docker", "name": "Docker", "aliases": ["docker", "doceker", "容器"], "category": "开发工具", "source": "official", "versions": ["最新稳定版"], "official_url": "https://docs.docker.com/desktop/", "install_kind": "official"},
    {"id": "nginx", "name": "Nginx", "aliases": ["nginx"], "category": "服务器", "source": "github", "repo": "nginx/nginx", "versions": ["1.28.0", "1.26.3"], "package": {"windows": "nginx.nginx", "macos": "nginx", "linux": "nginx"}},
    {"id": "go", "name": "Go", "aliases": ["go", "golang"], "category": "编程语言", "source": "go", "versions": ["1.24.5", "1.23.11"], "package": {"windows": "GoLang.Go", "macos": "go", "linux": "golang-go"}},
    {"id": "rust", "name": "Rust", "aliases": ["rust", "rustup"], "category": "编程语言", "source": "github", "repo": "rust-lang/rust", "versions": ["1.88.0", "1.87.0"], "package": {"windows": "Rustlang.Rustup", "macos": "rustup-init", "linux": "rustup"}},
    {"id": "mongodb", "name": "MongoDB", "aliases": ["mongodb", "mongo"], "category": "数据库", "source": "official", "versions": ["8.0", "7.0"], "official_url": "https://www.mongodb.com/try/download/community", "install_kind": "official"},
    {"id": "postgresql", "name": "PostgreSQL", "aliases": ["postgresql", "postgres", "pgsql"], "category": "数据库", "source": "github", "repo": "postgres/postgres", "versions": ["17.5", "16.9", "15.13"], "package": {"windows": "PostgreSQL.PostgreSQL.17", "macos": "postgresql@17", "linux": "postgresql"}},
    {"id": "vscode", "name": "Visual Studio Code", "aliases": ["vscode", "vs code", "visual studio code"], "category": "IDE", "source": "official", "versions": ["最新稳定版"], "official_url": "https://code.visualstudio.com/Download", "install_kind": "official"},
    {"id": "idea", "name": "IntelliJ IDEA", "aliases": ["idea", "intellij", "intellij idea"], "category": "IDE", "source": "official", "versions": ["最新稳定版"], "official_url": "https://www.jetbrains.com/idea/download/", "install_kind": "official"},
    {"id": "homebrew", "name": "Homebrew", "aliases": ["homebrew", "brew"], "category": "包管理器", "source": "github", "repo": "Homebrew/brew", "versions": ["最新稳定版"], "platforms": ["macos", "linux"], "package": {"macos": "homebrew", "linux": "homebrew"}},
    {"id": "nvm", "name": "nvm", "aliases": ["nvm", "node version manager"], "category": "版本管理", "source": "github", "repo": "nvm-sh/nvm", "versions": ["0.40.3", "0.40.2"], "platforms": ["macos", "linux"], "package": {"macos": "nvm", "linux": "nvm"}},
]


def public_catalog() -> list[dict[str, Any]]:
    return [
        {key: value for key, value in item.items() if key not in {"aliases", "repo", "package", "install_directory"}}
        for item in SOFTWARE_CATALOG
    ]


def find_software(value: str) -> dict[str, Any] | None:
    needle = value.casefold().strip()
    exact = next(
        (item for item in SOFTWARE_CATALOG if needle in {item["id"], item["name"].casefold()}),
        None,
    )
    if exact:
        return exact
    matches: list[tuple[int, dict[str, Any]]] = []
    for item in SOFTWARE_CATALOG:
        for alias in item["aliases"]:
            position = needle.find(alias.casefold())
            if position >= 0:
                matches.append((len(alias), item))
    return max(matches, key=lambda match: match[0])[1] if matches else None
