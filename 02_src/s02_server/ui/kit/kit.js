/* kit.js - 零依赖桌面端主题切换与轻量 Toast 工具 */
(function (global) {
  "use strict";

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    return theme;
  }

  function initTheme(storageKey = "clash-speed-theme") {
    let saved = null;
    try {
      saved = global.localStorage.getItem(storageKey);
    } catch (_) {
      saved = null;
    }
    const prefersDark =
      global.matchMedia && global.matchMedia("(prefers-color-scheme: dark)").matches;
    return applyTheme(saved === "dark" || saved === "light" ? saved : prefersDark ? "dark" : "light");
  }

  function toggleTheme(storageKey = "clash-speed-theme") {
    const current = document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light";
    const next = current === "dark" ? "light" : "dark";
    applyTheme(next);
    try {
      global.localStorage.setItem(storageKey, next);
    } catch (_) {
      // 隐私模式或受限环境忽略存储失败
    }
    return next;
  }

  function toast(message, durationMs = 2600) {
    let stack = document.querySelector(".ui-toast-stack, .toast-stack");
    if (!stack) {
      stack = document.createElement("div");
      stack.className = "ui-toast-stack";
      stack.setAttribute("aria-live", "polite");
      document.body.appendChild(stack);
    }
    const item = document.createElement("div");
    item.className = "ui-toast";
    item.textContent = String(message || "");
    stack.appendChild(item);
    global.setTimeout(() => item.remove(), durationMs);
    return item;
  }

  global.UIKit = { initTheme, toggleTheme, toast };
})(window);
