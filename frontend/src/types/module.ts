import type { BehaviorSpec, ComponentNode } from "@/types/page";

export interface ReusableModuleDefinition {
  root: ComponentNode;
  behaviors: BehaviorSpec;
}

export interface ReusableModuleCandidate extends ReusableModuleDefinition {
  candidateId: string;
  moduleId: string;
  version: string;
  title: string;
  description: string;
  category: string;
  tags: string[];
  nodeCount: number;
  estimatedTokens: number;
  sourceNodeIds: string[];
}

export interface ReusableModuleAsset extends ReusableModuleDefinition {
  id: string;
  version: string;
  title: string;
  description: string;
  category: string;
  tags: string[];
  enabled: boolean;
  nodeCount: number;
  estimatedTokens: number;
  sourcePageId?: string | null;
  sourceRunId?: string | null;
  usageCount: number;
  createdAt: string;
  updatedAt: string;
}

export interface ReusableModuleSummary {
  id: string;
  version: string;
  title: string;
  description: string;
  category: string;
  tags: string[];
  enabled: boolean;
  nodeCount: number;
  estimatedTokens: number;
  usageCount: number;
  sourcePageId?: string | null;
  sourceRunId?: string | null;
  updatedAt: string;
}

export interface ReusableModuleSaveResult {
  module: ReusableModuleAsset;
  created: boolean;
  message: string;
}
