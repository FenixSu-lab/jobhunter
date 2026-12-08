import io

p = "jobhunter/platforms/zhilian.py"
s = io.open(p, encoding="utf-8").read()

start = s.find("    async def _try_send_chat(self, message: str) -> bool:")
end = s.find("    async def greet_batch(", start)
if start < 0 or end < 0:
    raise SystemExit("block not found")

new = '''    async def _try_send_chat(self, message: str) -> bool:
        """在已打开的聊天气泡里输入并发送招呼语。

        关键点：
          - 智联聊天框可能是 textarea，也可能是 contenteditable
          - 也可能在 iframe 里，所以遍历 document + 同源 iframe
          - 输入必须用原生 setter + InputEvent，否则 Vue 不认
          - 发送按钮文本可能是「发送」，找不到就回车兜底
          - 最后用「会话里出现我们消息的片段」做端到端校验
        """
        if not message:
            return False

        doc_ctx = (
            "const vis = e => e && e.offsetParent !== null;"
            "const docs = [document];"
            "for (const f of Array.from(document.querySelectorAll('iframe'))) {"
            "  try { if (f.contentDocument) docs.push(f.contentDocument); } catch (err) {}"
            "}"
        )

        # 1) 等输入框出现（最多 12s）
        find_js = (
            "JSON.stringify((() => {"
            + doc_ctx
            + "for (const d of docs) {"
            "  const el = Array.from(d.querySelectorAll('textarea,[contenteditable=\\"true\\"]')).filter(vis)[0];"
            "  if (el) return {ok:true, tag: el.tagName};"
            "}"
            "return {ok:false};"
            "})())"
        )
        found = False
        for _ in range(12):
            r = await self.eval_json(find_js)
            if r and r.get("ok"):
                found = True
                break
            await self._tab.sleep(1)
        if not found:
            return False

        # 2) 写入文本
        set_js = (
            "JSON.stringify((() => {"
            + doc_ctx
            + "let el = null;"
            "for (const d of docs) {"
            "  el = Array.from(d.querySelectorAll('textarea,[contenteditable=\\"true\\"]')).filter(vis)[0];"
            "  if (el) break;"
            "}"
            "if (!el) return {ok:false};"
            f"const msg = {json.dumps(message, ensure_ascii=False)};"
            "el.focus();"
            "if (el.tagName === 'TEXTAREA') {"
            "  const desc = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value');"
            "  desc.set.call(el, msg);"
            "} else { el.textContent = msg; }"
            "el.dispatchEvent(new InputEvent('input', {bubbles:true, data:msg, inputType:'insertText'}));"
            "el.dispatchEvent(new Event('change', {bubbles:true}));"
            "return {ok:true, len:(el.value || el.textContent || '').length};"
            "})())"
        )
        r = await self.eval_json(set_js)
        if not (r and r.get("ok")):
            return False
        await self._tab.sleep(1)

        # 3) 发送：优先点按钮
        click_js = (
            "JSON.stringify((() => {"
            + doc_ctx
            + "for (const d of docs) {"
            "  const b = Array.from(d.querySelectorAll('button,a,div[class*=\\"btn\\"],span[class*=\\"btn\\"],div[class*=\\"send\\"]'))"
            "    .filter(vis).find(x => /^(发送|send)$/i.test((x.textContent||'').trim()));"
            "  if (b) { b.click(); return {ok:true, how:'button'}; }"
            "}"
            "return {ok:false};"
            "})())"
        )
        s = await self.eval_json(click_js)
        await self._tab.sleep(1)

        # 3b) 回车兜底
        if not (s and s.get("ok")):
            try:
                from nodriver import cdp

                await self._tab.send(cdp.input_.dispatch_key_event(
                    "keyDown", key="Enter", code="Enter", windows_virtual_key_code=13,
                ))
                await self._tab.send(cdp.input_.dispatch_key_event(
                    "keyUp", key="Enter", code="Enter", windows_virtual_key_code=13,
                ))
            except Exception:
                pass
            await self._tab.sleep(1)

        # 4) 校验：会话正文里出现消息片段
        probe = message[:12]
        chk = await self.eval_json(
            "JSON.stringify((() => {"
            "const t = document.body.innerText || '';"
            f"const p = {json.dumps(probe, ensure_ascii=False)};"
            "return {ok: t.indexOf(p) >= 0};"
            "})())"
        )
        if chk and chk.get("ok"):
            return True
        # 按钮点到了但正文还没刷出来，按已发送处理（避免重复发送）
        return bool(s and s.get("ok"))

'''

s = s[:start] + new + s[end:]
io.open(p, "w", encoding="utf-8").write(s)
print("rewrote _try_send_chat")
