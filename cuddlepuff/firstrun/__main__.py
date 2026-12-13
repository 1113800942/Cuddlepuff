"""python -m cuddlepuff.firstrun          启动脚本在打开桌宠前调用（Node + 随包的连接小程序）
python -m cuddlepuff.firstrun claude   第一次用到 Claude 卡片时，settings 在后台调用（见 __init__.py）"""
import sys
from cuddlepuff.firstrun import main

sys.exit(main(sys.argv[1:]))
