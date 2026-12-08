"""多平台求职自动化系统。

架构：
    jobhunter
      ├── core/          抽象与算法（平台无关）
      │   ├── base.py    PlatformAdapter 抽象 + 统一数据结构 + 注册表
      │   └── scoring.py 岗位匹配打分引擎
      ├── platforms/     各平台适配器（boss.py / zhilian.py / liepin.py / ...）
      └── cli.py         命令行入口
"""
__version__ = "0.1.0"