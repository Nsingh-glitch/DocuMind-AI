import type { GoogleDriveFile } from "../types";

const GOOGLE_API_SCRIPT = "https://apis.google.com/js/api.js";
const PICKER_MIME_TYPES = [
  "application/pdf",
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  "text/plain",
  "text/markdown",
  "application/vnd.google-apps.document",
  "application/vnd.google-apps.presentation",
  "application/vnd.google-apps.spreadsheet",
].join(",");

interface PickerDocument {
  id?: string;
  name?: string;
  mimeType?: string;
}

interface PickerResponse {
  action: string;
  docs?: PickerDocument[];
}

interface PickerView {
  setMimeTypes(mimeTypes: string): PickerView;
  setIncludeFolders(include: boolean): PickerView;
}

interface Picker {
  setVisible(visible: boolean): void;
}

interface PickerBuilder {
  setAppId(appId: string): PickerBuilder;
  setOAuthToken(token: string): PickerBuilder;
  setDeveloperKey(key: string): PickerBuilder;
  setTitle(title: string): PickerBuilder;
  addView(view: PickerView): PickerBuilder;
  enableFeature(feature: string): PickerBuilder;
  setCallback(callback: (response: PickerResponse) => void): PickerBuilder;
  build(): Picker;
}

interface PickerNamespace {
  Action: { PICKED: string; CANCEL: string };
  DocsView: new (viewId: string) => PickerView;
  Feature: { MULTISELECT_ENABLED: string };
  PickerBuilder: new () => PickerBuilder;
  ViewId: { DOCS: string };
}

interface GoogleApi {
  load(api: string, callback: () => void): void;
}

declare global {
  interface Window {
    gapi?: GoogleApi;
    google?: { picker?: PickerNamespace };
  }
}

let pickerLoadPromise: Promise<PickerNamespace> | null = null;

async function loadPickerApi(): Promise<PickerNamespace> {
  if (window.google?.picker) return window.google.picker;
  if (!pickerLoadPromise) {
    pickerLoadPromise = (async () => {
      if (!window.gapi) {
        await new Promise<void>((resolve, reject) => {
          let script = document.querySelector<HTMLScriptElement>(
            `script[src="${GOOGLE_API_SCRIPT}"]`,
          );
          if (!script) {
            script = document.createElement("script");
            script.src = GOOGLE_API_SCRIPT;
            script.async = true;
            script.defer = true;
            document.head.appendChild(script);
          }
          script.addEventListener("load", () => resolve(), { once: true });
          script.addEventListener(
            "error",
            () => reject(new Error("Google Picker could not be loaded.")),
            { once: true },
          );
          if (window.gapi) resolve();
        });
      }

      await new Promise<void>((resolve, reject) => {
        if (!window.gapi) {
          reject(new Error("Google API client did not initialize."));
          return;
        }
        try {
          window.gapi.load("picker", resolve);
        } catch {
          reject(new Error("Google Picker could not be initialized."));
        }
      });

      const picker = window.google?.picker;
      if (!picker) throw new Error("Google Picker is unavailable.");
      return picker;
    })().catch((error: unknown) => {
      pickerLoadPromise = null;
      throw error;
    });
  }
  return pickerLoadPromise;
}

export async function openGoogleDrivePicker(options: {
  accessToken: string;
  developerKey: string;
  appId: string;
}): Promise<GoogleDriveFile[]> {
  const pickerApi = await loadPickerApi();
  return new Promise((resolve) => {
    const view = new pickerApi.DocsView(pickerApi.ViewId.DOCS)
      .setIncludeFolders(false)
      .setMimeTypes(PICKER_MIME_TYPES);
    const picker = new pickerApi.PickerBuilder()
      .setAppId(options.appId)
      .setOAuthToken(options.accessToken)
      .setDeveloperKey(options.developerKey)
      .setTitle("Choose files to add to DocuMind")
      .addView(view)
      .enableFeature(pickerApi.Feature.MULTISELECT_ENABLED)
      .setCallback((response) => {
        if (response.action === pickerApi.Action.CANCEL) {
          resolve([]);
          return;
        }
        if (response.action !== pickerApi.Action.PICKED) return;
        resolve(
          (response.docs ?? [])
            .filter(
              (file): file is PickerDocument & { id: string } =>
                typeof file.id === "string" && file.id.length > 0,
            )
            .map((file) => ({
              id: file.id,
              name: file.name || "Google Drive document",
              mimeType: file.mimeType || "application/octet-stream",
            })),
        );
      })
      .build();
    picker.setVisible(true);
  });
}
