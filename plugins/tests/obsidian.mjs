import { load, JSON_SCHEMA } from "js-yaml";
export const parseYaml = text => load(text, {schema: JSON_SCHEMA});
export class TFile {
  constructor(path, mtime = 0) {
    this.path = path;
    const name = path.split("/").pop();
    this.basename = name.replace(/\.[^.]+$/, "");
    this.parent = { path: path.slice(0, -name.length - 1) };
    this.extension = name.split(".").pop();
    this.stat = {mtime};
  }
}
export const messages = [];
export class Modal {}
export class Menu {}
let mathLoaded=false;
export async function loadMathJax(){await new Promise(resolve=>setTimeout(resolve,5));mathLoaded=true;}
export const renderMath = text => {
  if(!mathLoaded)throw Error("MathJax not loaded");
  return document.createTextNode(text);
};
export function finishRenderMath() {}
export class Notice { constructor(message) { messages.push(message); } }
export class ItemView {
  constructor(leaf) {
    this.leaf = leaf;
    this.app = leaf.app;
    this.contentEl = leaf.el;
    this.disposers = [];
  }
  register(fn) { this.disposers.push(fn); }
  async onOpen() {}
  async setState() {}
}
export class Plugin {
  constructor(app) {
    this.app = app;
    this.commands = {};
    this.disposers = [];
  }
  addCommand(command) { this.commands[command.id] = command.callback; }
  registerView(type, create) { this.app.views[type] = create; }
  registerHoverLinkSource() {}
  registerEvent(event) { this.register(event); }
  register(fn) { this.disposers.push(fn); }
  addRibbonIcon(icon, label, click) { this.ribbon = click; }
}

export function addIcon() {}
