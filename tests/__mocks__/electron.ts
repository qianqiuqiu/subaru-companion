import { vi } from "vitest";

export const app = {
  getAppPath: vi.fn(() => ""),
  isPackaged: false,
  getPath: vi.fn(() => ""),
  whenReady: vi.fn(() => Promise.resolve()),
  setAppUserModelId: vi.fn(),
  setLoginItemSettings: vi.fn(),
  on: vi.fn(),
  quit: vi.fn()
};

export const BrowserWindow = vi.fn(() => ({
  loadFile: vi.fn(() => Promise.resolve()),
  on: vi.fn(),
  show: vi.fn(),
  hide: vi.fn(),
  focus: vi.fn(),
  isVisible: vi.fn(() => true),
  isDestroyed: vi.fn(() => false),
  webContents: { send: vi.fn() },
  setMenuBarVisibility: vi.fn(),
  setAlwaysOnTop: vi.fn()
}));

export const ipcMain = {
  on: vi.fn(),
  handle: vi.fn(),
  removeHandler: vi.fn()
};

export const ipcRenderer = {
  on: vi.fn(),
  send: vi.fn(),
  invoke: vi.fn(),
  removeListener: vi.fn()
};

export const contextBridge = {
  exposeInMainWorld: vi.fn()
};

export const screen = {
  getPrimaryDisplay: vi.fn(() => ({
    bounds: { x: 0, y: 0, width: 1920, height: 1080 },
    workAreaSize: { width: 1920, height: 1040 }
  })),
  getAllDisplays: vi.fn(() => [])
};

export const desktopCapturer = {
  getSources: vi.fn(() => Promise.resolve([]))
};

export const globalShortcut = {
  register: vi.fn(),
  unregisterAll: vi.fn()
};

export const Menu = {
  buildFromTemplate: vi.fn()
};

export const Tray = vi.fn(() => ({
  setToolTip: vi.fn(),
  setContextMenu: vi.fn(),
  on: vi.fn()
}));

export const nativeImage = {
  createFromDataURL: vi.fn()
};
