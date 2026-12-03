import "./styles.css";
import "@a2ui/lit";
import { renderMarkdown } from "@a2ui/markdown-it";
import { setMarkdownRenderer } from "@a2ui/web_core/catalogs/basic/v1";
import { StewardConsole } from "./console";

setMarkdownRenderer(renderMarkdown);
customElements.define("steward-console", StewardConsole);
if ("serviceWorker" in navigator) {
  void navigator.serviceWorker.register("/sw.js");
}
