import streamlit as st
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from bs4 import BeautifulSoup
import re
import time
import datetime
import math
from urllib.parse import urljoin, urlparse
import concurrent.futures

# ==========================================
# 0. 【設定エリア】質疑応答事例の目次URL
# ==========================================
QA_PRESETS = {
    "所得税": "https://www.nta.go.jp/law/shitsugi/shotoku/01.htm", # 所得税目次
    "法人税": "https://www.nta.go.jp/law/shitsugi/hojin/01.htm",   # 法人税目次
    "消費税": "https://www.nta.go.jp/law/shitsugi/shohi/01.htm",   # 消費税目次
    "相続税": "https://www.nta.go.jp/law/shitsugi/sozoku/01.htm",  # 相続税目次
    "印紙税": "https://www.nta.go.jp/law/shitsugi/inshi/01.htm",   # 印紙税目次
    "法定調書": "https://www.nta.go.jp/law/shitsugi/hotei/01.htm", # 法定調書
    "源泉所得税": "https://www.nta.go.jp/law/shitsugi/gensen/01.htm", # 源泉
}

# ==========================================
# 1. Q&A専用クローラー
# ==========================================
class QACrawler:
    def __init__(self, start_url):
        self.start_url = start_url
        parsed = urlparse(start_url)
        # ドメイン (https://www.nta.go.jp)
        self.base_domain = f"{parsed.scheme}://{parsed.netloc}"
        
        self.session = requests.Session()
        retries = Retry(total=3, backoff_factor=1, status_forcelist=[500, 502, 503, 504])
        self.session.mount("https://", HTTPAdapter(max_retries=retries))
        self.session.headers.update({'User-Agent': 'Mozilla/5.0 Tax_QA_Scraper/1.0'})

    def fetch_soup(self, url):
        try:
            res = self.session.get(url, timeout=20)
            if res.status_code != 200: return None
            
            # 文字化け対策
            content = res.content
            text = ""
            try:
                text = content.decode('utf-8')
            except:
                try:
                    text = content.decode('cp932')
                except:
                    res.encoding = res.apparent_encoding
                    text = res.text
            
            return BeautifulSoup(text, 'html.parser')
        except:
            return None

    def get_qa_links(self):
        """
        目次ページ（start_url）から、個別のQ&Aページへのリンクを全取得する
        ※質疑応答事例は目次が複数ページ（01.htm, 02.htm...）に分かれていないことが多いが、
          念のためリンク構造を深く探索する
        """
        links = []
        visited = set()
        queue = [self.start_url]
        
        # 簡易的に、最初の目次ページにある「詳細リンク」を全部集める
        # (質疑応答事例のTOPは、カテゴリ一覧になっていることが多い)
        
        soup = self.fetch_soup(self.start_url)
        if not soup: return []

        # col-main 内のリンクを探す
        main_div = soup.find('div', class_='col-main') or soup
        
        for a in main_div.find_all('a', href=True):
            href = a['href']
            full_url = urljoin(self.start_url, href)
            
            # ゴミ除外
            if any(x in href for x in [".pdf", "#", "index.htm", "sitemap"]): continue
            
            # 重要: 質疑応答事例の個別ページは "/law/shitsugi/" を含むことが多い
            if "/law/shitsugi/" in full_url and full_url not in visited:
                # 目次ページ自体(01.htmなど)は除外したいが、構造が複雑なため
                # ここでは「末尾が.htm」であるものを候補とする
                if full_url.endswith('.htm') or full_url.endswith('.html'):
                    links.append(full_url)
                    visited.add(full_url)
        
        return links

    def clean_qa_text(self, soup, url):
        """
        Q&AページのHTMLから「タイトル」「質問」「回答」を綺麗に抜く
        """
        # タイトル取得
        h1 = soup.find('h1')
        title = h1.get_text().strip() if h1 else "No Title"
        
        # 本文エリア
        div_main = soup.find('div', class_='col-main') or soup
        
        # 不要タグ削除
        for t in div_main.find_all(['script', 'style', 'header', 'footer', 'iframe', 'nav', 'aside']): 
            t.decompose()
        # パンくずリストなども削除
        for t in div_main.find_all(class_=re.compile(r'(breadcrumb|menu|side)')):
            t.decompose()

        # 質疑応答事例は通常、
        # <h3>【照会要旨】</h3> ...
        # <h3>【回答要旨】</h3> ...
        # という構造になっていることが多い
        
        raw_text = div_main.get_text(separator="\n")
        
        # 整形
        lines = []
        for line in raw_text.split('\n'):
            line = line.strip()
            if not line: continue
            if any(x in line for x in ["ページの先頭へ", "Copyright", "国税庁"]): continue
            
            # 見出しをMarkdown化
            if "照会要旨" in line or "質問" in line:
                lines.append(f"\n### ❓ {line}")
            elif "回答要旨" in line or "回答" in line:
                lines.append(f"\n### 💡 {line}")
            elif "関係法令" in line:
                lines.append(f"\n#### ⚖️ {line}")
            else:
                lines.append(line)

        return f"# {title}\n\n" + "\n".join(lines) + f"\n\n[元ページ]({url})"

    def process_url(self, url):
        soup = self.fetch_soup(url)
        if not soup: return None
        # 目次ページっぽければスキップ（タイトルで判定）
        title = soup.find('h1').get_text() if soup.find('h1') else ""
        if "目次" in title or "一覧" in title: return None
        
        return self.clean_qa_text(soup, url)

    def crawl_all(self, log_container=None):
        # 1. リンク収集
        if log_container: log_container.info(f"🔍 目次から質問リストを作成しています...: {self.start_url}")
        links = self.get_qa_links()
        
        # もしリンクが少なすぎる場合（目次の目次だった場合など）、再帰的に探すべきだが
        # 今回は簡易版として、収集したリンクに対して実行する
        
        total_links = len(links)
        if log_container: log_container.success(f"📌 {total_links} 件の質疑応答事例を発見しました。取得を開始します。")
        
        if total_links == 0:
            return ""

        # 2. 並列取得
        results = []
        completed = 0
        progress_bar = st.progress(0)
        status_text = st.empty()

        # サーバー負荷を考慮し、並列数は控えめに
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
            future_to_url = {executor.submit(self.process_url, url): url for url in links}
            
            for future in concurrent.futures.as_completed(future_to_url):
                try:
                    data = future.result()
                    if data:
                        results.append(data)
                        results.append("\n\n---\n\n")
                except:
                    pass
                
                completed += 1
                progress_bar.progress(min(completed/total_links, 1.0))
                status_text.text(f"📥 取得中... {completed}/{total_links}")

        if log_container: log_container.success("🎉 全件取得完了！")
        return "".join(results)

# ==========================================
# 2. アプリ画面UI
# ==========================================
st.set_page_config(page_title="質疑応答事例 スクレイパー", layout="wide", page_icon="💡")

with st.sidebar:
    st.title("💡 質疑応答事例ツール")
    st.markdown("基本通達ではなく、**具体的なQ&A（質疑応答事例）**を取得します。")
    
    # 税目選択
    target_tax = st.selectbox("税目を選択", list(QA_PRESETS.keys()))
    
    st.divider()
    st.info("※質疑応答事例はページ数が多いため、取得に数分かかる場合があります。")
    start_btn = st.button("🚀 Q&Aを取得する", type="primary")

st.title("💡 国税庁 質疑応答事例スクレイパー")

if start_btn:
    target_url = QA_PRESETS[target_tax]
    
    st.write(f"### 📥 {target_tax} の質疑応答事例を取得中...")
    log_box = st.container(height=150, border=True)
    
    crawler = QACrawler(target_url)
    text = crawler.crawl_all(log_box)
    
    if text:
        today = datetime.datetime.now().strftime('%Y%m%d')
        fname = f"質疑応答事例_{target_tax}_{today}.md"
        
        st.success(f"✅ 取得完了！ ({len(text)}文字)")
        st.download_button(
            label="💾 Markdownをダウンロード",
            data=text,
            file_name=fname,
            mime="text/markdown",
            type="primary"
        )
    else:
        st.error("データの取得に失敗しました。")