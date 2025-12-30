from flask import Flask, render_template, jsonify, request
from flask_cors import CORS
import threading
import json
import os
import datetime
import time
import random
import requests
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.service import Service as ChromeService
from webdriver_manager.chrome import ChromeDriverManager
import logging

# 配置
DATA_DIR = "data"
OUTPUT_FILE = os.path.join(DATA_DIR, "mp_articles.jsonl")
CONFIG_FILE = "config.json"
BASE_URL = "https://mp.weixin.qq.com"

# 设置日志
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class MPScraper:
    def __init__(self):
        self.driver = None
        self.session = requests.Session()
        self.token = ""
        self.fakeid = ""
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        }
        
        # 确保数据目录存在
        os.makedirs(DATA_DIR, exist_ok=True)

    def login(self):
        print("启动浏览器，请扫码登录微信公众平台...")
        options = webdriver.ChromeOptions()
        # options.add_argument('--headless') # 首次登录需要扫码，不能 headless
        
        # 使用 webdriver-manager 自动管理 ChromeDriver
        service = ChromeService(ChromeDriverManager().install())
        self.driver = webdriver.Chrome(service=service, options=options)
        
        self.driver.get(BASE_URL)

        # 等待用户扫码登录，检测 URL 中是否包含 token
        try:
            WebDriverWait(self.driver, 120).until(
                lambda d: "token=" in d.current_url
            )
            print("登录成功！")
        except Exception as e:
            print("登录超时或失败，请重试。")
            self.driver.quit()
            raise e

        # 获取 Token 和 Cookie
        current_url = self.driver.current_url
        self.token = current_url.split("token=")[1].split("&")[0]
        print(f"Token: {self.token}")

        selenium_cookies = self.driver.get_cookies()
        for cookie in selenium_cookies:
            self.session.cookies.set(cookie['name'], cookie['value'])
        
        # 关闭浏览器，后续使用 requests
        self.driver.quit()

    def search_account(self, name):
        """搜索公众号，获取 fakeid"""
        search_url = f"{BASE_URL}/cgi-bin/searchbiz"
        params = {
            "action": "search_biz",
            "token": self.token,
            "lang": "zh_CN",
            "f": "json",
            "ajax": "1",
            "query": name,
            "begin": "0",
            "count": "5",
        }
        
        try:
            resp = self.session.get(search_url, params=params, headers=self.headers)
            data = resp.json()
            if data.get("base_resp", {}).get("ret") == 0:
                list_data = data.get("list", [])
                if list_data:
                    # 默认取第一个匹配项
                    best_match = list_data[0]
                    print(f"找到公众号: {best_match['nickname']} (fakeid: {best_match['fakeid']})")
                    return best_match['fakeid'], best_match['nickname']
            else:
                print(f"搜索失败: {data}")
        except Exception as e:
            print(f"搜索异常: {e}")
        
        return None, None

    def get_articles(self, fakeid, nickname):
        """获取公众号历史文章"""
        appmsg_url = f"{BASE_URL}/cgi-bin/appmsg"
        articles = []
        
        # 翻页逻辑（为了演示安全，这里默认只抓前5页，约25篇）
        max_pages = 3 
        
        for i in range(max_pages):
            params = {
                "token": self.token,
                "lang": "zh_CN",
                "f": "json",
                "ajax": "1",
                "action": "list_ex",
                "begin": str(i * 5),
                "count": "5",
                "query": "",
                "fakeid": fakeid,
                "type": "9",
            }
            
            try:
                resp = self.session.get(appmsg_url, params=params, headers=self.headers)
                data = resp.json()
                
                if data.get("base_resp", {}).get("ret") == 0:
                    msg_list = data.get("app_msg_list", [])
                    if not msg_list:
                        break
                        
                    for msg in msg_list:
                        item = {
                            "title": msg.get("title"),
                            "digest": msg.get("digest"),
                            "link": msg.get("link"),
                            "create_time": msg.get("create_time"),
                            "cover": msg.get("cover"),
                            "aid": msg.get("aid"),
                            "account_name": nickname,
                            "fakeid": fakeid
                        }
                        articles.append(item)
                        self.save_article(item)
                    
                    print(f"  - 第 {i+1} 页: 抓取 {len(msg_list)} 篇")
                    # 增加翻页延时，避免触发频率限制
                    sleep_time = random.randint(15, 25)
                    print(f"  - 休息 {sleep_time} 秒...")
                    time.sleep(sleep_time) 
                else:
                    print(f"  - 获取列表失败: {data}")
                    break
            except Exception as e:
                print(f"  - 请求异常: {e}")
                break
                
        return articles

    def save_article(self, article):
        with open(OUTPUT_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(article, ensure_ascii=False) + "\n")

    def run(self):
        # 1. 登录
        self.login()
        
        # 2. 读取配置
        if not os.path.exists(CONFIG_FILE):
            print("配置文件不存在")
            return
            
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            config = json.load(f)
            
        provinces = config.get("provinces", {})
        
        # 3. 遍历抓取
        for prov, names in provinces.items():
            print(f"\n正在处理省份: {prov}")
            for name in names:
                print(f"搜索: {name}")
                fakeid, nickname = self.search_account(name)
                
                if fakeid:
                    # 搜索到公众号后，模拟点击进入的思考时间
                    time.sleep(random.randint(3, 8))
                    
                    self.get_articles(fakeid, nickname)
                    
                    # 每个公众号之间增加较长时间的休息，避免账号被封
                    sleep_time = random.randint(30, 60)
                    print(f"公众号 [{name}] 处理完毕，休息 {sleep_time} 秒...")
                    time.sleep(sleep_time)
                else:
                    print(f"未找到公众号: {name}")

app = Flask(__name__)
CORS(app)  # 允许跨域请求，解决 403 问题
scraper_thread = None

def load_articles():
    articles = []
    if not os.path.exists(OUTPUT_FILE):
        return articles
    
    seen = set()
    with open(OUTPUT_FILE, "r", encoding="utf-8") as f:
        for line in f:
            try:
                line = line.strip()
                if not line: continue
                data = json.loads(line)
                link = data.get("link")
                if link in seen:
                    continue
                seen.add(link)
                
                # 格式化时间
                ct = data.get("create_time")
                if ct:
                    dt = datetime.datetime.fromtimestamp(int(ct))
                    data["date_str"] = dt.strftime("%Y-%m-%d %H:%M")
                    data["timestamp"] = int(ct)
                else:
                    data["date_str"] = "未知时间"
                    data["timestamp"] = 0
                
                articles.append(data)
            except Exception as e:
                logger.error(f"Error parsing line: {e}")
    
    # 按时间倒序
    articles.sort(key=lambda x: x["timestamp"], reverse=True)
    return articles

def group_articles(articles):
    accounts = {}
    for art in articles:
        fakeid = art.get("fakeid", "unknown")
        account_name = art.get("account_name", "")
        
        if fakeid not in accounts:
            accounts[fakeid] = {
                "name": account_name, 
                "articles": []
            }
        accounts[fakeid]["articles"].append(art)
    return accounts

@app.route('/')
def index():
    articles = load_articles()
    accounts = group_articles(articles)
    return render_template('index.html', 
                         accounts=accounts, 
                         total_articles=len(articles),
                         generate_time=datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                         scraper_status="Running" if scraper_thread and scraper_thread.is_alive() else "Stopped")

@app.route('/start_scraper', methods=['POST'])
def start_scraper():
    global scraper_thread
    if scraper_thread and scraper_thread.is_alive():
        return jsonify({"status": "error", "message": "Scraper is already running"})
    
    def run_scraper():
        try:
            # 每次运行创建新的实例，确保状态重置
            new_scraper = MPScraper()
            new_scraper.run()
        except Exception as e:
            logger.error(f"Scraper error: {e}", exc_info=True)

    try:
        scraper_thread = threading.Thread(target=run_scraper)
        scraper_thread.start()
        return jsonify({"status": "success", "message": "Scraper started. Please check the browser window to scan QR code."})
    except Exception as e:
        logger.error(f"Failed to start thread: {e}")
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/stop_scraper', methods=['POST'])
def stop_scraper():
    # 注意：强行停止线程比较复杂，这里只是个示例接口
    # 实际可以通过标志位控制 scraper 停止
    return jsonify({"status": "warning", "message": "Stop functionality not fully implemented yet."})

if __name__ == '__main__':
    app.run(debug=True, port=5000)
