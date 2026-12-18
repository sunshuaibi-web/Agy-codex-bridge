import {
  App,
  applyDocumentTheme,
  applyHostStyleVariables,
} from "@modelcontextprotocol/ext-apps";
import { mount } from "./controller.js";
const app = new App({ name: "双 Agent 实时对话", version: "2.1.0" }, {});
mount(app, applyDocumentTheme, applyHostStyleVariables);
