export interface ComponentPropDefinition {
  name: string;
  label: string;
  type:
    | "string"
    | "textarea"
    | "number"
    | "boolean"
    | "color"
    | "select"
    | "json";
  default?: unknown;
  options?: string[];
}

export interface CustomComponentManifest {
  id: string;
  version: string;
  name: string;
  title: string;
  description: string;
  category: string;
  acceptsChildren: boolean;
  events: string[];
  props: ComponentPropDefinition[];
  entryFile: string;
}

export interface ComponentFilePatch {
  path: string;
  content: string;
}

export interface CodePatchRequest {
  baseVersion?: string | null;
  summary: string;
  manifest: CustomComponentManifest;
  files: ComponentFilePatch[];
}

export interface CodeValidationIssue {
  code: string;
  path: string;
  message: string;
}

export interface CodeValidationResult {
  valid: boolean;
  compiled: boolean;
  previewId?: string;
  issues: CodeValidationIssue[];
}

export interface CustomComponentVersionView {
  componentId: string;
  version: string;
  manifest: CustomComponentManifest;
  compiled: boolean;
  createdAt: string;
  previewId?: string;
}

export interface CustomComponentDetail extends CustomComponentVersionView {
  files: ComponentFilePatch[];
}

export interface CodePatchResult {
  saved: boolean;
  validation: CodeValidationResult;
  component?: CustomComponentVersionView;
}
