import { VersionGraph } from '@start9labs/start-sdk'
import { current } from './current'
import { v_0_1_0_0 } from './v0.1.0_0'
import { v_0_9_8_0 } from './v0.9.8_0'
import { v_0_9_9_0 } from './v0.9.9_0'
import { v_0_9_9_5_0 } from './v0.9.9.5_0'
import { v_1_0_0_0 } from './v1.0.0_0'
import { v_1_0_1_0 } from './v1.0.1_0'
import { v_1_0_2_0 } from './v1.0.2_0'

export const versionGraph = VersionGraph.of({
  current,
  other: [v_1_0_2_0, v_1_0_1_0, v_1_0_0_0, v_0_9_9_5_0, v_0_9_9_0, v_0_9_8_0, v_0_1_0_0],
})
