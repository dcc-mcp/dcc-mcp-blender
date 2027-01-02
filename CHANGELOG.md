# Changelog

## [0.2.37](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.2.36...v0.2.37) (2027-01-02)


### Features

* advertise the bound render lifecycle in Blender discovery ([a925f0c](https://github.com/dcc-mcp/dcc-mcp-blender/commit/a925f0cb43adb271f2bd765a8b2f350dc5f061c2))


### Bug Fixes

* honor explicit pose key interpolation and verify readback ([129ddaa](https://github.com/dcc-mcp/dcc-mcp-blender/commit/129ddaadce7b5bc8e3a6802df011f394c8e17198))
* rearm initial contact pairs after verified separation ([5e98808](https://github.com/dcc-mcp/dcc-mcp-blender/commit/5e98808a596a4b9d2145ce6459ec4e5480d20b6f))

## [0.2.36](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.2.35...v0.2.36) (2026-12-30)


### Features

* add Grease Pencil authoring and guarded conversion tools ([#444](https://github.com/dcc-mcp/dcc-mcp-blender/issues/444)) ([20e5655](https://github.com/dcc-mcp/dcc-mcp-blender/commit/20e5655029712a8c91c5a81d001723235ca33583))
* add read-only Grease Pencil inspection skill ([#441](https://github.com/dcc-mcp/dcc-mcp-blender/issues/441)) ([e158cb4](https://github.com/dcc-mcp/dcc-mcp-blender/commit/e158cb40100887db058aa11acd846704d9250532))
* add typed curve, text, metaball, and volume skills ([#417](https://github.com/dcc-mcp/dcc-mcp-blender/issues/417)) ([3e29ea8](https://github.com/dcc-mcp/dcc-mcp-blender/commit/3e29ea8cfb762b840425074c49e9c116f8fb98d5))
* add typed sculpting and painting skills ([#416](https://github.com/dcc-mcp/dcc-mcp-blender/issues/416)) ([77143fb](https://github.com/dcc-mcp/dcc-mcp-blender/commit/77143fba7dbdc102677a4863708fadfcccab00c2))
* allow deterministic fixed triangulation in cloth motion audits ([#447](https://github.com/dcc-mcp/dcc-mcp-blender/issues/447)) ([60d2afc](https://github.com/dcc-mcp/dcc-mcp-blender/commit/60d2afc645c6f4a62a9a2ba404e0150533afbcc8))
* attach objects to pose bones while preserving the world transform ([#442](https://github.com/dcc-mcp/dcc-mcp-blender/issues/442)) ([4629b10](https://github.com/dcc-mcp/dcc-mcp-blender/commit/4629b108342c5ff79664d126442bf3dc508679fc))
* **events:** connect native render callbacks to scoped lifecycle receipts ([#472](https://github.com/dcc-mcp/dcc-mcp-blender/issues/472)) ([5d1a8d6](https://github.com/dcc-mcp/dcc-mcp-blender/commit/5d1a8d6f203a586aadf73db4b734f07a08b6ce00))
* **physics:** add opt-in self-contact screening to audit_cloth_motion ([#453](https://github.com/dcc-mcp/dcc-mcp-blender/issues/453)) ([30af6f6](https://github.com/dcc-mcp/dcc-mcp-blender/commit/30af6f66ae64b6b6dead83f000933c59b4e0a496))
* **physics:** screen sampled cloth motion in a read-only snapshot ([#435](https://github.com/dcc-mcp/dcc-mcp-blender/issues/435)) ([1bee20a](https://github.com/dcc-mcp/dcc-mcp-blender/commit/1bee20adf155acaeddd1d948e740c90bcbec03d1)), refs [#440](https://github.com/dcc-mcp/dcc-mcp-blender/issues/440)
* **skills:** add blender-mesh-ops recipe pack and contract tests ([#443](https://github.com/dcc-mcp/dcc-mcp-blender/issues/443)) ([fbfb3cd](https://github.com/dcc-mcp/dcc-mcp-blender/commit/fbfb3cda156eb37b376672dcc2727bc5f096e3dc))
* **skills:** add explicit input_schema to blender-animation frame tools ([#458](https://github.com/dcc-mcp/dcc-mcp-blender/issues/458)) ([571d51c](https://github.com/dcc-mcp/dcc-mcp-blender/commit/571d51c09d9fe84dd0e1bb484cab7719777d9a24))
* **skills:** add explicit input_schema to blender-collection tools ([#467](https://github.com/dcc-mcp/dcc-mcp-blender/issues/467)) ([7183adb](https://github.com/dcc-mcp/dcc-mcp-blender/commit/7183adbd86bd5f61a48fe3262f9e29df71e01c2e))
* **skills:** add explicit input_schema to blender-geometry core tools ([#459](https://github.com/dcc-mcp/dcc-mcp-blender/issues/459)) ([826b7a2](https://github.com/dcc-mcp/dcc-mcp-blender/commit/826b7a20ac5971ca1b02b3b0b69d28f60dec4609))
* **skills:** add explicit input_schema to blender-lighting core tools ([#463](https://github.com/dcc-mcp/dcc-mcp-blender/issues/463)) ([12cbbd0](https://github.com/dcc-mcp/dcc-mcp-blender/commit/12cbbd020fc48304ffa2c49303893a3de253dca7))
* **skills:** add explicit input_schema to blender-materials core tools ([#456](https://github.com/dcc-mcp/dcc-mcp-blender/issues/456)) ([d5cf022](https://github.com/dcc-mcp/dcc-mcp-blender/commit/d5cf022a79736b63498b32331a64697a4bfcd53c))
* **skills:** add explicit input_schema to blender-mesh tools ([#462](https://github.com/dcc-mcp/dcc-mcp-blender/issues/462)) ([3da18c1](https://github.com/dcc-mcp/dcc-mcp-blender/commit/3da18c1cd1dff51870edd49162d6e875faf8e6c6))
* **skills:** add explicit input_schema to blender-objects core tools ([#454](https://github.com/dcc-mcp/dcc-mcp-blender/issues/454)) ([bf1a56d](https://github.com/dcc-mcp/dcc-mcp-blender/commit/bf1a56d73820127309fdcac0b903a344b68aec6c))
* **skills:** add explicit input_schema to remaining blender-scene tools ([#469](https://github.com/dcc-mcp/dcc-mcp-blender/issues/469)) ([912b7f7](https://github.com/dcc-mcp/dcc-mcp-blender/commit/912b7f7fbf38200c4af783d0441e665718139362))


### Bug Fixes

* allow sibling pose components in the same action channel bag ([#446](https://github.com/dcc-mcp/dcc-mcp-blender/issues/446)) ([f279fbb](https://github.com/dcc-mcp/dcc-mcp-blender/commit/f279fbb65f22061016d7a9ecb82b428ec6d425d3))
* avoid importing unloaded packages during provenance checks ([#438](https://github.com/dcc-mcp/dcc-mcp-blender/issues/438)) ([59f909a](https://github.com/dcc-mcp/dcc-mcp-blender/commit/59f909adc45ce2a29454292bc2dc63e81ce8b9c3))
* declare Blender scene and material queries as read-only ([#424](https://github.com/dcc-mcp/dcc-mcp-blender/issues/424)) ([bd62911](https://github.com/dcc-mcp/dcc-mcp-blender/commit/bd629118be44478f66eae943ef9a81c6c915ca67))
* **postcondition:** align save and typed-data readbacks with dcc_mcp_core ([#473](https://github.com/dcc-mcp/dcc-mcp-blender/issues/473)) ([893ec8e](https://github.com/dcc-mcp/dcc-mcp-blender/commit/893ec8ec5b934bdd62c4bfb657d6b118e1371a37))
* prune disjoint V bands before spending the UV overlap budget ([#434](https://github.com/dcc-mcp/dcc-mcp-blender/issues/434)) ([6acc88a](https://github.com/dcc-mcp/dcc-mcp-blender/commit/6acc88a5087ec9de20f8f8a9bca35313468c9f46))
* **resources:** keep scene lifecycle callbacks persistent across file reopen ([#466](https://github.com/dcc-mcp/dcc-mcp-blender/issues/466)) ([c7109c6](https://github.com/dcc-mcp/dcc-mcp-blender/commit/c7109c660acc76c1a5f8cb3301595f3f2ad69255))


### Documentation

* mention the official Blender Lab MCP server in the comparison ([#450](https://github.com/dcc-mcp/dcc-mcp-blender/issues/450)) ([4bdc373](https://github.com/dcc-mcp/dcc-mcp-blender/commit/4bdc3732bb3ce9a175cda606137f35f16c097b56))

## [0.2.35](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.2.34...v0.2.35) (2026-12-26)


### Features

* add Asset Browser and library override skills ([#432](https://github.com/dcc-mcp/dcc-mcp-blender/issues/432)) ([d5cebb4](https://github.com/dcc-mcp/dcc-mcp-blender/commit/d5cebb47b2c4cbd9eac02499ca970ef2b3eebb14))
* add guarded Blender viewport framing tool ([#418](https://github.com/dcc-mcp/dcc-mcp-blender/issues/418)) ([2d02928](https://github.com/dcc-mcp/dcc-mcp-blender/commit/2d029283da0d476eceb038f8f4414259744e9e4f))
* add motion tracking and masking skills ([#430](https://github.com/dcc-mcp/dcc-mcp-blender/issues/430)) ([ea4fc9c](https://github.com/dcc-mcp/dcc-mcp-blender/commit/ea4fc9ca467692213c58e2d28f9349ac4fc1401e))
* add reference-driven modeling state quality checks ([#413](https://github.com/dcc-mcp/dcc-mcp-blender/issues/413)) ([6bf4235](https://github.com/dcc-mcp/dcc-mcp-blender/commit/6bf4235f053abdaeeb6f79e500650f814f174852))
* add Video Sequencer and audio skills ([#414](https://github.com/dcc-mcp/dcc-mcp-blender/issues/414)) ([5c6d3c2](https://github.com/dcc-mcp/dcc-mcp-blender/commit/5c6d3c222563c2cc952ad3fd548ca7e6f4b69f5b))
* expand animation coverage with Actions, NLA state, and animation data ([#415](https://github.com/dcc-mcp/dcc-mcp-blender/issues/415)) ([5ddac38](https://github.com/dcc-mcp/dcc-mcp-blender/commit/5ddac384b043baf23f93855c6539a8592f661952))
* expand compositor and image-processing skills ([#429](https://github.com/dcc-mcp/dcc-mcp-blender/issues/429)) ([a3ce25d](https://github.com/dcc-mcp/dcc-mcp-blender/commit/a3ce25d4d37ec37b2d48a9bc3ea5acc78389591f))


### Bug Fixes

* detect registered Blender mesh operators before calling them ([#426](https://github.com/dcc-mcp/dcc-mcp-blender/issues/426)) ([c58abdd](https://github.com/dcc-mcp/dcc-mcp-blender/commit/c58abdd9dcee6401e3c8c7f2623e90a2bd3b4b2d))
* **groom:** preserve existing material color when no hair color is given ([#422](https://github.com/dcc-mcp/dcc-mcp-blender/issues/422)) ([d463082](https://github.com/dcc-mcp/dcc-mcp-blender/commit/d46308236d87564aa8bff11bbccad0591780f23b))
* load node_groups in append_from_blend and link_from_blend ([#423](https://github.com/dcc-mcp/dcc-mcp-blender/issues/423)) ([f2680f2](https://github.com/dcc-mcp/dcc-mcp-blender/commit/f2680f2ac8af78f5d30fbac0fbaae51762560619))


### Code Refactoring

* normalize Blender skill taxonomy and routing metadata ([#431](https://github.com/dcc-mcp/dcc-mcp-blender/issues/431)) ([160ba65](https://github.com/dcc-mcp/dcc-mcp-blender/commit/160ba65acd516eb5909c32a23f443b4c4765b5cb))


### Documentation

* refresh the generated DCC Buddy host matrix pointer ([#433](https://github.com/dcc-mcp/dcc-mcp-blender/issues/433)) ([2d91769](https://github.com/dcc-mcp/dcc-mcp-blender/commit/2d9176967fc44c08c0a0a089107f59178e7d7c12))

## [0.2.34](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.2.33...v0.2.34) (2026-12-21)


### Features

* expose the current Blender service UUID without borrowing it ([#394](https://github.com/dcc-mcp/dcc-mcp-blender/issues/394)) ([f2c620c](https://github.com/dcc-mcp/dcc-mcp-blender/commit/f2c620c2054f4b6a9db720b450a1b8d0f930f8ad))
* guard Blender selections with current scene object references ([#409](https://github.com/dcc-mcp/dcc-mcp-blender/issues/409)) ([68af3b8](https://github.com/dcc-mcp/dcc-mcp-blender/commit/68af3b8fbccbca6c4581c1d776b5a5cf414a31ba))

## [0.2.33](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.2.32...v0.2.33) (2026-12-20)


### Features

* expose current selection in Blender object listings ([#403](https://github.com/dcc-mcp/dcc-mcp-blender/issues/403)) ([cbe69ba](https://github.com/dcc-mcp/dcc-mcp-blender/commit/cbe69ba8a1d38919c7c8615a63f55b420c24bcb8))


### Performance Improvements

* keep the Blender UI dispatcher responsive between related requests ([#404](https://github.com/dcc-mcp/dcc-mcp-blender/issues/404)) ([c6586b4](https://github.com/dcc-mcp/dcc-mcp-blender/commit/c6586b42d02bce705fc1b3f03e1be0bee86ab7d7))


### Documentation

* **readme:** place Overview/Features up front and unify Showcase sections ([#407](https://github.com/dcc-mcp/dcc-mcp-blender/issues/407)) ([5d9f4bf](https://github.com/dcc-mcp/dcc-mcp-blender/commit/5d9f4bf5f448e6025ef6ce2f4362e35b6f78f393))
* **showcase:** add Antigravity + Gemini Neon Extra High pure Computer-Use Blender architecture demo ([dc810f3](https://github.com/dcc-mcp/dcc-mcp-blender/commit/dc810f3cf3e818c0115d0aa69043f33e8efe8fa0))

## [0.2.32](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.2.31...v0.2.32) (2026-12-13)


### Features

* **packaging:** verify upstream Core Authenticode signatures on win64 ([#392](https://github.com/dcc-mcp/dcc-mcp-blender/issues/392)) ([0274ff1](https://github.com/dcc-mcp/dcc-mcp-blender/commit/0274ff1176b305ddd4a323e105549406611ddb90))
* refresh DCC Buddy branding for Blender ([#399](https://github.com/dcc-mcp/dcc-mcp-blender/issues/399)) ([efa26fc](https://github.com/dcc-mcp/dcc-mcp-blender/commit/efa26fcf38e1d423a79fd3598bdfe652b69c52ef))

## [0.2.31](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.2.30...v0.2.31) (2026-12-11)


### Features

* add reusable reference-fit validation tools ([#360](https://github.com/dcc-mcp/dcc-mcp-blender/issues/360)) ([0b8374c](https://github.com/dcc-mcp/dcc-mcp-blender/commit/0b8374cecd293c2c859f24f7e26a8459237ccac9))
* add typed Blender mesh edge intent ([#382](https://github.com/dcc-mcp/dcc-mcp-blender/issues/382)) ([27032b7](https://github.com/dcc-mcp/dcc-mcp-blender/commit/27032b7e761dd8e0e7b3a1f8716118a18232b3f7))
* add typed Blender pose bone keyframes ([#383](https://github.com/dcc-mcp/dcc-mcp-blender/issues/383)) ([2d584a8](https://github.com/dcc-mcp/dcc-mcp-blender/commit/2d584a8eabed6fe184133a08b2ec81bbcdaf5865))
* author particle bursts and inspect emitter lifetimes ([19d6031](https://github.com/dcc-mcp/dcc-mcp-blender/commit/19d6031f1c480422b4fedaf807d92d8821f94cd1))
* export Blender modeling state ([2a2b919](https://github.com/dcc-mcp/dcc-mcp-blender/commit/2a2b919d636a9137ee9f0e07d0e0119d853ff20c))
* sample evaluated armature landmarks ([fe2ceb0](https://github.com/dcc-mcp/dcc-mcp-blender/commit/fe2ceb051b11fa07b02caea0908c6a89231791e8))
* verify rollback for face materials and pose edits ([c2d4a81](https://github.com/dcc-mcp/dcc-mcp-blender/commit/c2d4a8179ab865e68bcb10aafffcd210e9dcfe94))


### Bug Fixes

* avoid formatting native handles in script results ([#398](https://github.com/dcc-mcp/dcc-mcp-blender/issues/398)) ([798a9f8](https://github.com/dcc-mcp/dcc-mcp-blender/commit/798a9f89452b92aabe22bb9b884ecf8a19f3422d))
* **install:** preserve venv symlink path for --python interpreter ([#395](https://github.com/dcc-mcp/dcc-mcp-blender/issues/395)) ([08bcb05](https://github.com/dcc-mcp/dcc-mcp-blender/commit/08bcb05eb4878bde81d25eec5af9002fec1e49b6))
* isolate landmark evaluation from live pose edits ([c724723](https://github.com/dcc-mcp/dcc-mcp-blender/commit/c7247237aa1297fa32dad68836917644ff5b82aa))
* label blender bootstrap batch sessions as standalone ([#380](https://github.com/dcc-mcp/dcc-mcp-blender/issues/380)) ([8c89630](https://github.com/dcc-mcp/dcc-mcp-blender/commit/8c89630a682b4b8e7986459e9dac11d4125dfd6f))
* reject negative scale in assembly checks ([#385](https://github.com/dcc-mcp/dcc-mcp-blender/issues/385)) ([f068d06](https://github.com/dcc-mcp/dcc-mcp-blender/commit/f068d06ace189fc8b68d29e51b98c189b98e0be5))
* require dcc-mcp-core 0.22.2 for the shared registry ([#390](https://github.com/dcc-mcp/dcc-mcp-blender/issues/390)) ([3d28089](https://github.com/dcc-mcp/dcc-mcp-blender/commit/3d28089eb302eae1463293839368b9506b985f02))
* require evaluated emitters for particle inspection ([65d0dea](https://github.com/dcc-mcp/dcc-mcp-blender/commit/65d0deaa07eab508c59b11abf6771f6a1c60b04a))
* stop pre-existing addon UI server before headless bootstrap ([#393](https://github.com/dcc-mcp/dcc-mcp-blender/issues/393)) ([773e71e](https://github.com/dcc-mcp/dcc-mcp-blender/commit/773e71efaa00a09b9b9fb5499b6a3e84976c2ced))


### Documentation

* map in-blender assistant patterns to adapter integration directions ([#397](https://github.com/dcc-mcp/dcc-mcp-blender/issues/397)) ([ec8da1d](https://github.com/dcc-mcp/dcc-mcp-blender/commit/ec8da1dfe5bb1bb6d93d09758a75b925b3c33fa0))
* map reference-driven authoring ideas to adapter workflow ([#396](https://github.com/dcc-mcp/dcc-mcp-blender/issues/396)) ([7e371bb](https://github.com/dcc-mcp/dcc-mcp-blender/commit/7e371bbffdfb3111edb3694abf0138a9408eddde))
* refresh Blender agent CLI guidance ([#384](https://github.com/dcc-mcp/dcc-mcp-blender/issues/384)) ([47e627e](https://github.com/dcc-mcp/dcc-mcp-blender/commit/47e627e92fa3f8a6a2ea84e1a3b237059194eb4c))
* refresh the generated DCC-MCP host matrix pointer ([#377](https://github.com/dcc-mcp/dcc-mcp-blender/issues/377)) ([29f82a4](https://github.com/dcc-mcp/dcc-mcp-blender/commit/29f82a454f369cb77d676820e30b6588bb18e3f0))
* remove provider-specific groom guidance ([#374](https://github.com/dcc-mcp/dcc-mcp-blender/issues/374)) ([2c5cbc2](https://github.com/dcc-mcp/dcc-mcp-blender/commit/2c5cbc229fbd4e9e78ddeda819ec54fbb9da8650))

## [0.2.30](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.2.29...v0.2.30) (2026-11-20)


### Features

* add asset build validation contract ([b28bf47](https://github.com/dcc-mcp/dcc-mcp-blender/commit/b28bf47b1b4233f7222e8893d57f36c7c90205ae))

## [0.2.29](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.2.28...v0.2.29) (2026-11-19)


### Features

* add isolated tree diagnostic renders ([d92f183](https://github.com/dcc-mcp/dcc-mcp-blender/commit/d92f183fd009bd0931085dce3b54a0fe618dd306))
* add photographic Cycles render profiles ([#349](https://github.com/dcc-mcp/dcc-mcp-blender/issues/349)) ([23c531a](https://github.com/dcc-mcp/dcc-mcp-blender/commit/23c531a6423b23a35ff43ad3d321b039b5b51fb6))
* enforce photographic Blender render contract ([3ae60af](https://github.com/dcc-mcp/dcc-mcp-blender/commit/3ae60af500d607dc435249cb34ab00f61f3704cf))
* harden photographic shot validation ([7350280](https://github.com/dcc-mcp/dcc-mcp-blender/commit/735028086658f1c8d70e40a70ebe86685a0b5456))


### Bug Fixes

* **audio:** add fail-closed native output readback and attributable surplus error ([#346](https://github.com/dcc-mcp/dcc-mcp-blender/issues/346)) ([aadb7b9](https://github.com/dcc-mcp/dcc-mcp-blender/commit/aadb7b91416ff640e53606c682d22cc745e583a4))
* complete photographic render contract ([#357](https://github.com/dcc-mcp/dcc-mcp-blender/issues/357)) ([fa0ba15](https://github.com/dcc-mcp/dcc-mcp-blender/commit/fa0ba15a91ed26118abc37e1f8481cc69633f745))
* harden photographic contract validation ([01e5542](https://github.com/dcc-mcp/dcc-mcp-blender/commit/01e5542bd9772935ec70e24736fc7d567ac6cec1))
* harden tree diagnostic provenance and worker lifecycle ([fad1cbf](https://github.com/dcc-mcp/dcc-mcp-blender/commit/fad1cbf8c477ed53363f3c249642ee9309c92dfe))
* preserve failed worker status and diagnostic errors ([a0c4e8f](https://github.com/dcc-mcp/dcc-mcp-blender/commit/a0c4e8f98db1a8ab0c242bceeb45f71e8ca7061b))
* share owned tree render lifecycle and recoverable receipts ([2b60807](https://github.com/dcc-mcp/dcc-mcp-blender/commit/2b60807789489e412f278c92ac509d3cc777b90b))
* validate photographic post graph ([8422441](https://github.com/dcc-mcp/dcc-mcp-blender/commit/8422441fc7c7b033ae88249c115aa8f7f9fb262a))
* validate tree workers across fresh headless host lifecycles ([a783d4a](https://github.com/dcc-mcp/dcc-mcp-blender/commit/a783d4a4b940b02692c0d2bd3a5501d4bc8071b1))

## [0.2.28](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.2.27...v0.2.28) (2026-11-09)


### Documentation

* triage issue [#188](https://github.com/dcc-mcp/dcc-mcp-blender/issues/188) findings and guard render output-format contract ([c445c47](https://github.com/dcc-mcp/dcc-mcp-blender/commit/c445c47c82461766ce70fdc5bd9ac47d19eb365c))

## [0.2.27](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.2.26...v0.2.27) (2026-11-06)


### Bug Fixes

* make the main-thread dispatch timeout budget configurable ([8e6373d](https://github.com/dcc-mcp/dcc-mcp-blender/commit/8e6373df62d94676846c12bd55dfcba86fe09a07))
* preserve unrelated MCP servers when merging host config ([da1b44e](https://github.com/dcc-mcp/dcc-mcp-blender/commit/da1b44e69b4d2f544356d59eb212dea25c889d1f))
* reject conflicting options/timeout keyword and isolate default-budget test ([741edc1](https://github.com/dcc-mcp/dcc-mcp-blender/commit/741edc1e90d8ace7cfc482f737b15685709171b3))
* scope MCP product detection per server and reject invalid TOML ([9ee036f](https://github.com/dcc-mcp/dcc-mcp-blender/commit/9ee036f725cc75a705dcda5e87d8e62153e83a61))
* **setup:** align root inline TOML key detection with the scanner ([c772072](https://github.com/dcc-mcp/dcc-mcp-blender/commit/c772072c3999ff241739f0744d31053abb6cdd48))
* **setup:** exact product identity, py37-safe TOML merge and atomic writes ([61ff313](https://github.com/dcc-mcp/dcc-mcp-blender/commit/61ff313b0cbe62831161c783f26b4d5420b1f671))


### Documentation

* **audio:** make native mixdown evidence recomputable and attributable ([cd2d72d](https://github.com/dcc-mcp/dcc-mcp-blender/commit/cd2d72ddb395d3c3b0d727dde789ead8670a097b))
* **audio:** reproduce native mixdown PCM surplus and accuracy abort ([4655f08](https://github.com/dcc-mcp/dcc-mcp-blender/commit/4655f08865d52fa35edfb956e792395782bc0935))
* **readme:** add positioning, Try this, and Related links ([a73e219](https://github.com/dcc-mcp/dcc-mcp-blender/commit/a73e2190afaf7eb5478ae583a5f36299c198d61b))
* **readme:** link Installation before Quick Start in intro ([a24c013](https://github.com/dcc-mcp/dcc-mcp-blender/commit/a24c0134d9edf2c61bb451e72ad245bb85db356a))
* refresh the generated DCC-MCP host matrix pointer ([#335](https://github.com/dcc-mcp/dcc-mcp-blender/issues/335)) ([f617553](https://github.com/dcc-mcp/dcc-mcp-blender/commit/f617553bfe8f08b7f5003a893260445dee6972bd))

## [0.2.26](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.2.25...v0.2.26) (2026-10-24)


### Bug Fixes

* support Blender 5.0-5.2 compositor compatibility ([#333](https://github.com/dcc-mcp/dcc-mcp-blender/issues/333)) ([088b4fd](https://github.com/dcc-mcp/dcc-mcp-blender/commit/088b4fd93ef244a633b6c0d675e543bae4817fed))

## [0.2.25](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.2.24...v0.2.25) (2026-10-23)


### Features

* **render:** expose native CPU thread controls ([567fec6](https://github.com/dcc-mcp/dcc-mcp-blender/commit/567fec69dfb3aed03ffd5c6e71c73ff01c740146))


### Bug Fixes

* suppress console window when cancelling background render jobs ([712dbe5](https://github.com/dcc-mcp/dcc-mcp-blender/commit/712dbe55d73d3e14899cdbb90ceac568581284ed))

## [0.2.24](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.2.23...v0.2.24) (2026-10-21)


### Bug Fixes

* report loaded data block names for append and link ([b68b6d6](https://github.com/dcc-mcp/dcc-mcp-blender/commit/b68b6d66ea046a5280ca0a54a1cd03db863ea469))

## [0.2.23](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.2.22...v0.2.23) (2026-10-21)


### Features

* add bounded per-face material assignment and readback ([0b926c1](https://github.com/dcc-mcp/dcc-mcp-blender/commit/0b926c1ebb203700364772efd5f7e24c001b5aad))
* **audio:** isolate saved-snapshot WAV export jobs ([b41274e](https://github.com/dcc-mcp/dcc-mcp-blender/commit/b41274e443b4eab438317c27373af66a1adcde2a))
* expose selected-to-active bake projection controls ([6ade29d](https://github.com/dcc-mcp/dcc-mcp-blender/commit/6ade29d51a9e782642168613143f08d5367fe0bc))
* **render:** submit saved scenes as isolated render jobs ([2ac59b5](https://github.com/dcc-mcp/dcc-mcp-blender/commit/2ac59b5f4a332f9306520229f1daa412d4a0b567))


### Bug Fixes

* allow empty sequencers in portable scene copies ([458d838](https://github.com/dcc-mcp/dcc-mcp-blender/commit/458d838baba20bad6acae4112b62d896830ca80f))
* compare PNG file timestamps through consistent APIs ([1ba474f](https://github.com/dcc-mcp/dcc-mcp-blender/commit/1ba474f314ea2c5c35eeadc70bcd59d15775ea83))
* correct fluid-specific bake guidance ([c779cb9](https://github.com/dcc-mcp/dcc-mcp-blender/commit/c779cb9703949ec4512d42237b2f5802ecbe1840))
* validate PNG render output before resuming ([80c9710](https://github.com/dcc-mcp/dcc-mcp-blender/commit/80c97106be58b01c996599f0869a6adc133c4573))
* verify scene save completion and file readback ([029a378](https://github.com/dcc-mcp/dcc-mcp-blender/commit/029a378a268a0d2b3b93a89cdf97f2faa5be6ab4))


### Documentation

* **audio:** archive exact tested candidate as non-executable evidence ([b87c854](https://github.com/dcc-mcp/dcc-mcp-blender/commit/b87c854d66a649018f0b7d05b482b9d97a20a7c1))

## [0.2.22](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.2.21...v0.2.22) (2026-10-17)


### Features

* add explicit ownership leases for shared Blender servers ([#313](https://github.com/dcc-mcp/dcc-mcp-blender/issues/313)) ([3b34096](https://github.com/dcc-mcp/dcc-mcp-blender/commit/3b340965f851953dd754b93d77e3f99e814a7a9d))

## [0.2.21](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.2.20...v0.2.21) (2026-10-15)


### Features

* add camera optics keyframes and fractional render timebase ([cbe8dbe](https://github.com/dcc-mcp/dcc-mcp-blender/commit/cbe8dbe05e4cae8baf8311e755cf564a46ae9899))

## [0.2.20](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.2.19...v0.2.20) (2026-10-13)


### Features

* support JPEG, TIFF and BMP in background render jobs ([082c6ba](https://github.com/dcc-mcp/dcc-mcp-blender/commit/082c6ba8a01c9a272ed635bcd1f47f9ac90fb57e))


### Bug Fixes

* **multiview:** budget receipt IO retries without exceeding deadline ([c28bb3a](https://github.com/dcc-mcp/dcc-mcp-blender/commit/c28bb3aabc35fad6fa053b4ef2b37950774b1df1))
* **render:** preserve native denoise and output configuration ([2e10183](https://github.com/dcc-mcp/dcc-mcp-blender/commit/2e10183345ddb2134586bb1b418431d244c05742))
* resolve modifier input socket direction from a shared helper ([d71a694](https://github.com/dcc-mcp/dcc-mcp-blender/commit/d71a694da8666c6b95dcfd5114c5c838878b5999))
* select explicit driver channels without mutating sibling axes ([83aaf89](https://github.com/dcc-mcp/dcc-mcp-blender/commit/83aaf89d4152c5e281a1f0d41ab2eaa3ddf0534f))


### Documentation

* clarify Core gateway compatibility and isolated fallback ([810695f](https://github.com/dcc-mcp/dcc-mcp-blender/commit/810695f047bfa25ddb65b0a20ad655fa7cfb287b))
* route Blender production through existing extension reuse gate ([6c6e6d8](https://github.com/dcc-mcp/dcc-mcp-blender/commit/6c6e6d8c08e585e016a23d282855e5498fdb6967))

## [0.2.19](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.2.18...v0.2.19) (2026-10-13)


### Bug Fixes

* **portable-scene:** align out-of-root error wording with caller-declared docs ([3ca1e9e](https://github.com/dcc-mcp/dcc-mcp-blender/commit/3ca1e9e88dbecbf279f8ce7c09ee67002596e1d5))

## [0.2.18](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.2.17...v0.2.18) (2026-10-11)


### Documentation

* **portable-scene:** clarify containment is server-enforced but unpinned ([#299](https://github.com/dcc-mcp/dcc-mcp-blender/issues/299)) ([6188c9e](https://github.com/dcc-mcp/dcc-mcp-blender/commit/6188c9e059a18e7f78ab2cb340b8beae8954edb6))

## [0.2.17](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.2.16...v0.2.17) (2026-10-11)


### Documentation

* **portable-scene:** clarify allowed_output_root is caller-declared ([c9ab926](https://github.com/dcc-mcp/dcc-mcp-blender/commit/c9ab9268c85ef28eee678964917628ad38eed911))

## [0.2.16](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.2.15...v0.2.16) (2026-10-09)


### Bug Fixes

* enforce Blender executor and gateway contracts ([#289](https://github.com/dcc-mcp/dcc-mcp-blender/issues/289)) ([9bb0c95](https://github.com/dcc-mcp/dcc-mcp-blender/commit/9bb0c95ba9141bb339a21e799d73f7f951ba6a01))


### Documentation

* refresh the generated DCC-MCP host matrix pointer ([28dcb34](https://github.com/dcc-mcp/dcc-mcp-blender/commit/28dcb34cecdfee90deffb53a267d733cc49069d6))

## [0.2.15](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.2.14...v0.2.15) (2026-10-08)


### Bug Fixes

* read the report schema version through Core's own API ([#282](https://github.com/dcc-mcp/dcc-mcp-blender/issues/282)) ([eee4f24](https://github.com/dcc-mcp/dcc-mcp-blender/commit/eee4f242925597398563fdbba5cf926dd02d8131))
* wire the default dispatcher and host timer pump in GUI mode ([03a63fb](https://github.com/dcc-mcp/dcc-mcp-blender/commit/03a63fbd0338d7fa2217f7ffd4cb31e0d84280ab))


### Documentation

* **readme:** add the generated DCC-MCP host matrix pointer ([#284](https://github.com/dcc-mcp/dcc-mcp-blender/issues/284)) ([d84aa92](https://github.com/dcc-mcp/dcc-mcp-blender/commit/d84aa92e5170754172c00678854c7f4272beaf5f))

## [0.2.14](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.2.13...v0.2.14) (2026-10-03)


### Features

* add bounded data geometry and native typography ([#280](https://github.com/dcc-mcp/dcc-mcp-blender/issues/280)) ([8130d08](https://github.com/dcc-mcp/dcc-mcp-blender/commit/8130d08dbb55b33489e72145d07eeca4576505fb))
* **materials:** add MaterialX (.mtlx) export and import ([#276](https://github.com/dcc-mcp/dcc-mcp-blender/issues/276)) ([2075cec](https://github.com/dcc-mcp/dcc-mcp-blender/commit/2075cec02d93f1cea4e0904a10d0a982c305106c))
* save bounded portable native scene copies ([#279](https://github.com/dcc-mcp/dcc-mcp-blender/issues/279)) ([659b76d](https://github.com/dcc-mcp/dcc-mcp-blender/commit/659b76d7080a1f7e13ec66a26422f7d889f92469))


### Bug Fixes

* align closed curve schema with runtime bounds ([#281](https://github.com/dcc-mcp/dcc-mcp-blender/issues/281)) ([bf618bb](https://github.com/dcc-mcp/dcc-mcp-blender/commit/bf618bbeeb873537c8a6d4c8224b249acbdfb58b))
* request and verify USD material prims on export ([a8881ee](https://github.com/dcc-mcp/dcc-mcp-blender/commit/a8881ee1102ac646f0facaa90c59a5d36646f5e3)), closes [#277](https://github.com/dcc-mcp/dcc-mcp-blender/issues/277)

## [0.2.13](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.2.12...v0.2.13) (2026-10-01)


### Features

* add typed armature inspection and pose transforms ([#272](https://github.com/dcc-mcp/dcc-mcp-blender/issues/272)) ([ab76093](https://github.com/dcc-mcp/dcc-mcp-blender/commit/ab76093c50170f8f38785590d6d7d693613533d7))


### Bug Fixes

* **animation:** keep the posed value when keyframing an explicit frame ([#270](https://github.com/dcc-mcp/dcc-mcp-blender/issues/270)) ([cdf3fec](https://github.com/dcc-mcp/dcc-mcp-blender/commit/cdf3fec554bd968607741638467f1c52e88c01f2))
* configure Blender media type before output format ([#273](https://github.com/dcc-mcp/dcc-mcp-blender/issues/273)) ([d35d026](https://github.com/dcc-mcp/dcc-mcp-blender/commit/d35d026d7ea419a56459a07a90f76e064100416b))
* preserve named UV data across mode changes ([#274](https://github.com/dcc-mcp/dcc-mcp-blender/issues/274)) ([6adcf29](https://github.com/dcc-mcp/dcc-mcp-blender/commit/6adcf294f82c87ee1a4ae450cd9fcc35024d93d2))
* preserve native interchange option contracts ([#275](https://github.com/dcc-mcp/dcc-mcp-blender/issues/275)) ([0179517](https://github.com/dcc-mcp/dcc-mcp-blender/commit/0179517cb5382624e81288b0e9b53609874e8cc7))

## [0.2.12](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.2.11...v0.2.12) (2026-09-28)


### Features

* **lighting:** expose real IES photometric profiles on lights ([#263](https://github.com/dcc-mcp/dcc-mcp-blender/issues/263)) ([8e04977](https://github.com/dcc-mcp/dcc-mcp-blender/commit/8e04977ce5bf0258077296e1007a5b11c4cb7aaa))


### Documentation

* **interchange:** document glTF vertex split semantics for export_gltf ([ca6d6e1](https://github.com/dcc-mcp/dcc-mcp-blender/commit/ca6d6e1d979245630b07764382eb85c18e91e9b5))
* **interchange:** hedge the glTF vertex-split ratio guidance ([#269](https://github.com/dcc-mcp/dcc-mcp-blender/issues/269)) ([7e0b2f7](https://github.com/dcc-mcp/dcc-mcp-blender/commit/7e0b2f79356dc46c94e1f4d6d7fe6b5087302f31))
* **skills:** add dcc-blender-assembly-pitfalls failure-mode skill ([#265](https://github.com/dcc-mcp/dcc-mcp-blender/issues/265)) ([cf520d0](https://github.com/dcc-mcp/dcc-mcp-blender/commit/cf520d0ce18c5084757e06ac704caffe94c5f344))

## [0.2.11](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.2.10...v0.2.11) (2026-09-25)


### Bug Fixes

* **blender5x:** restore PYTHONPATH dropped by isolated Blender Python ([76f7acf](https://github.com/dcc-mcp/dcc-mcp-blender/commit/76f7acf9c780cca64da3552b85218465d936b643))
* **blender:** fail loudly when a stale user-level copy shadows the resolved runtime ([45ab2a4](https://github.com/dcc-mcp/dcc-mcp-blender/commit/45ab2a485b7c2275ec0a393542974d3ad0593f2d))
* **extension:** keep the public import contract across distribution channels ([#254](https://github.com/dcc-mcp/dcc-mcp-blender/issues/254)) ([f6254d9](https://github.com/dcc-mcp/dcc-mcp-blender/commit/f6254d922c7c4cbe24193d78ae84b23eca0cb608))
* **host-support:** report a named host support boundary instead of ModuleNotFoundError ([3cf6b59](https://github.com/dcc-mcp/dcc-mcp-blender/commit/3cf6b59767fbd62b214b03c41a293debc12f0f40))
* **objects:** preserve world transform when parenting a positioned object ([e240d30](https://github.com/dcc-mcp/dcc-mcp-blender/commit/e240d3062d51af10b9c546cfb581b3218a8ee724))
* **render:** reuse scene file_format in start_render_job ([#253](https://github.com/dcc-mcp/dcc-mcp-blender/issues/253)) ([b2d2c08](https://github.com/dcc-mcp/dcc-mcp-blender/commit/b2d2c083a4d3d355ff55996cba7a20ae135558fb))
* **render:** stop forcing OPTIX as the default render device ([#260](https://github.com/dcc-mcp/dcc-mcp-blender/issues/260)) ([019d03f](https://github.com/dcc-mcp/dcc-mcp-blender/commit/019d03fd388316b7e0b998804e26ef9dcea1f99f))


### Code Refactoring

* **blender:** raise the supported host baseline to Blender 4.5 ([#259](https://github.com/dcc-mcp/dcc-mcp-blender/issues/259)) ([7f0a169](https://github.com/dcc-mcp/dcc-mcp-blender/commit/7f0a16947c71dd23f4a2e69666f70dcf67d149ee))

## [0.2.10](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.2.9...v0.2.10) (2026-09-24)


### Features

* enforce arbitrary-execution opt-outs and compare Blender MCP options ([e7d20ca](https://github.com/dcc-mcp/dcc-mcp-blender/commit/e7d20ca5ed7f0851c8e0eb429a28718cfd3680e4))


### Bug Fixes

* **geometry-nodes:** create geometry node groups with a wired pass-through interface ([#243](https://github.com/dcc-mcp/dcc-mcp-blender/issues/243)) ([5e90ca3](https://github.com/dcc-mcp/dcc-mcp-blender/commit/5e90ca32f9fc642767e7a4bb52472cdcbb633c4c))
* **geometry-nodes:** report pass-through wiring truthfully ([19d4a06](https://github.com/dcc-mcp/dcc-mcp-blender/commit/19d4a0671b445624ebf493e1db7f69fcbfe58872))
* **lighting:** write the world background node that drives the output ([#245](https://github.com/dcc-mcp/dcc-mcp-blender/issues/245)) ([b3c3e22](https://github.com/dcc-mcp/dcc-mcp-blender/commit/b3c3e22726ec956cd0d5e6a495e00390a21c4cef))
* **lighting:** write world background color to the shader node socket ([#242](https://github.com/dcc-mcp/dcc-mcp-blender/issues/242)) ([7b4036b](https://github.com/dcc-mcp/dcc-mcp-blender/commit/7b4036b74fec5bce8f3e72315b5ed9d7002d3878))


### Documentation

* **geometry-nodes:** document the real add_geometry_nodes_modifier return contract ([#244](https://github.com/dcc-mcp/dcc-mcp-blender/issues/244)) ([5a28e29](https://github.com/dcc-mcp/dcc-mcp-blender/commit/5a28e29a0f605fa7a81c05fa8e0e75d7521f9aa0))

## [0.2.9](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.2.8...v0.2.9) (2026-09-23)


### Bug Fixes

* **install:** derive report schema_version from Core's published Install SOP document ([#229](https://github.com/dcc-mcp/dcc-mcp-blender/issues/229)) ([dd1236d](https://github.com/dcc-mcp/dcc-mcp-blender/commit/dd1236deebaadfe3bea8113f786e0fc67c9cd43b))

## [0.2.8](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.2.7...v0.2.8) (2026-09-23)


### Features

* add add-on lifecycle tools and NLA animation tools ([#226](https://github.com/dcc-mcp/dcc-mcp-blender/issues/226)) ([9a79183](https://github.com/dcc-mcp/dcc-mcp-blender/commit/9a79183eb112dd50a20c72199ee1520263e053ee))
* add image lifecycle and lighting detail tools ([#228](https://github.com/dcc-mcp/dcc-mcp-blender/issues/228)) ([be98ca2](https://github.com/dcc-mcp/dcc-mcp-blender/commit/be98ca2ea4bd540d83e345ee3ffbc13080725b1d))

## [0.2.7](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.2.6...v0.2.7) (2026-09-22)


### Features

* add Mantaflow fluid, Dynamic Paint, and particle authoring tools ([#223](https://github.com/dcc-mcp/dcc-mcp-blender/issues/223)) ([768faa2](https://github.com/dcc-mcp/dcc-mcp-blender/commit/768faa2945285c3edc5e89491a90505ff91d0177))


### Bug Fixes

* correct fluid and particle settings that never applied ([#225](https://github.com/dcc-mcp/dcc-mcp-blender/issues/225)) ([a50cc4f](https://github.com/dcc-mcp/dcc-mcp-blender/commit/a50cc4f569ca75d6a2dcb9e1d14451e86ac6922c))

## [0.2.6](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.2.5...v0.2.6) (2026-09-22)


### Features

* add blender-compositor skill for compositor authoring ([#220](https://github.com/dcc-mcp/dcc-mcp-blender/issues/220)) ([e6ac145](https://github.com/dcc-mcp/dcc-mcp-blender/commit/e6ac1454aef1ec04b2e931b9295d5840a9e77bdd))
* add render output configuration tools to blender-render ([#222](https://github.com/dcc-mcp/dcc-mcp-blender/issues/222)) ([a3d3742](https://github.com/dcc-mcp/dcc-mcp-blender/commit/a3d3742adc88cd1ef1b9cf6e74fd91e313c4e935))

## [0.2.5](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.2.4...v0.2.5) (2026-09-19)


### Features

* publish Blender assets for ComfyUI ([#215](https://github.com/dcc-mcp/dcc-mcp-blender/issues/215)) ([9a74660](https://github.com/dcc-mcp/dcc-mcp-blender/commit/9a74660e121f7320591880579684d40204ebcfeb))


### Bug Fixes

* add layer/stage taxonomy metadata to bundled skills ([266d63e](https://github.com/dcc-mcp/dcc-mcp-blender/commit/266d63edb3b49d8b7a0b0ad3da7bdb44214cefd7))
* make camera tool contracts discoverable and safe ([#212](https://github.com/dcc-mcp/dcc-mcp-blender/issues/212)) ([6f583af](https://github.com/dcc-mcp/dcc-mcp-blender/commit/6f583af3a31af034011825aa5b4389e37a730738))


### Documentation

* link to the available website gallery ([f7e8936](https://github.com/dcc-mcp/dcc-mcp-blender/commit/f7e89363a2cf66241877282b67591db5e0dd4285))
* showcase crate lookdev and UV evidence ([7ba4ea6](https://github.com/dcc-mcp/dcc-mcp-blender/commit/7ba4ea62cf593be192ce789f7ecc7e49dd2d7b14))

## [0.2.4](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.2.3...v0.2.4) (2026-09-10)


### Features

* add bounded live RNA queries and modifier readback ([5b79eac](https://github.com/dcc-mcp/dcc-mcp-blender/commit/5b79eac942748a984afad757d19ed393b3ec49e0))
* add bounded mesh component discovery ([63833b3](https://github.com/dcc-mcp/dcc-mcp-blender/commit/63833b3eb8ae5a0b57dda5e2785a441d8aac5645))
* add bounded UV quality audit and layout export ([5f5d04d](https://github.com/dcc-mcp/dcc-mcp-blender/commit/5f5d04d4c98cafd3b5b4454039aad0207f01f179))
* add isolated multiview and wire render jobs ([661e136](https://github.com/dcc-mcp/dcc-mcp-blender/commit/661e136273bd4aaa0760ebb310257fd05f64c26e))
* add revision-guarded Geometry Nodes interfaces ([8651ccc](https://github.com/dcc-mcp/dcc-mcp-blender/commit/8651cccbb0c911d7840bc6a689af90c104d677c4))
* add solid pointed arch modeling tool ([a4d7cfe](https://github.com/dcc-mcp/dcc-mcp-blender/commit/a4d7cfeb979c425b72a08456de2dacfc8ab2f99c))
* export shared UV atlases with explicit budgets ([99a92cd](https://github.com/dcc-mcp/dcc-mcp-blender/commit/99a92cd28fb9f426807aa85f773fd7f99da99b89))
* guard component edits with mesh revisions ([e1d6394](https://github.com/dcc-mcp/dcc-mcp-blender/commit/e1d6394723653c452bc49483b908f7eb4f2375b8))


### Bug Fixes

* discover registered Blender asset libraries ([d46aa1e](https://github.com/dcc-mcp/dcc-mcp-blender/commit/d46aa1e29436ff9e579a9d6eb348e54deb203934))
* flush E2E output before returning to process exit ([8493109](https://github.com/dcc-mcp/dcc-mcp-blender/commit/8493109651f5d5359271c39afe8dd2c3ad02475e))
* improve wire pass contrast and remove render noise ([7946b1e](https://github.com/dcc-mcp/dcc-mcp-blender/commit/7946b1e728ef93fa9c7cf9da27ac01b14b568745))
* isolate registered asset library scan failures ([e5c7511](https://github.com/dcc-mcp/dcc-mcp-blender/commit/e5c7511bf82fcf67b13a11d01632530aa688c831))
* preserve receipt failures during temporary cleanup ([8e61b64](https://github.com/dcc-mcp/dcc-mcp-blender/commit/8e61b642ac251fbb5228f8a48da3b47884519657))
* preserve skill search limits with semantic recall ([2ea9f56](https://github.com/dcc-mcp/dcc-mcp-blender/commit/2ea9f56bb0f9c2e359d813c38e6485838710564b))
* refresh UV handles after native mode changes ([3bf0359](https://github.com/dcc-mcp/dcc-mcp-blender/commit/3bf035939114c95c9663d8bf5030b4c051481ce5))
* reject shared edit meshes in UV quality tools ([5d780c6](https://github.com/dcc-mcp/dcc-mcp-blender/commit/5d780c609d23b8a8d3e9968a5b051567a6c4efae))
* require nonempty native Blender test evidence ([de3479d](https://github.com/dcc-mcp/dcc-mcp-blender/commit/de3479dabfffdf6d21c838c3d168ac34db202f4c))
* resolve Blender executable before changing worker directory ([fdaa4e9](https://github.com/dcc-mcp/dcc-mcp-blender/commit/fdaa4e9e367872c740ee62e0b0315effa5a9e0ab))
* resolve explicitly relative Blender launch paths ([1dee11d](https://github.com/dcc-mcp/dcc-mcp-blender/commit/1dee11dbbd0df07177a54acdf070db34b45f6458))
* respect active material image resources ([54c02b9](https://github.com/dcc-mcp/dcc-mcp-blender/commit/54c02b988f5325a2f2b7b1e14c01e0add43a3d2c))
* retry transient Windows render receipt conflicts ([e8de8a1](https://github.com/dcc-mcp/dcc-mcp-blender/commit/e8de8a1e340352f0ae923cd689ebff7d056f70cd))
* scope simulation cache operations ([364e46e](https://github.com/dcc-mcp/dcc-mcp-blender/commit/364e46ee844234f0a5d0098bfa8e5313e44d86af))
* support bounded larger meshes and headless CPU wire rendering ([5d54013](https://github.com/dcc-mcp/dcc-mcp-blender/commit/5d54013a63596f49551a6ad0fb3eb62381dcc056))
* support current Blender LTS APIs and CI ([3e0978f](https://github.com/dcc-mcp/dcc-mcp-blender/commit/3e0978f0592cdb0218364f671558f82e54ad9eec))
* validate material node trees and image resources ([368aba4](https://github.com/dcc-mcp/dcc-mcp-blender/commit/368aba404efbe37ae96ab90eb41668306a8efc49))

## [0.2.3](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.2.2...v0.2.3) (2026-08-25)


### Features

* support PNG background render jobs ([b8284b1](https://github.com/dcc-mcp/dcc-mcp-blender/commit/b8284b1ae295fd418403f7dedfb6ecb1a45a4f43))

## [0.2.2](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.2.1...v0.2.2) (2026-08-24)


### Features

* add agent-first install lifecycle ([#193](https://github.com/dcc-mcp/dcc-mcp-blender/issues/193)) ([f891d1a](https://github.com/dcc-mcp/dcc-mcp-blender/commit/f891d1a09904d4241ade73c121918ee74489dee4))
* add verified Blender modeling verbs ([#194](https://github.com/dcc-mcp/dcc-mcp-blender/issues/194)) ([eb25ac2](https://github.com/dcc-mcp/dcc-mcp-blender/commit/eb25ac2dbcdd8d1089e80fc721226f7169461825))


### Bug Fixes

* capture viewport at requested dimensions ([#192](https://github.com/dcc-mcp/dcc-mcp-blender/issues/192)) ([1c508c3](https://github.com/dcc-mcp/dcc-mcp-blender/commit/1c508c3a0acecb9c03ba9ae25f8d218724b3ee80))
* clear mesh selection before face extraction ([e8e7c07](https://github.com/dcc-mcp/dcc-mcp-blender/commit/e8e7c077c33c6d4eefb3dfc48e7e430a576292e3))
* support Blender 5 startup installs ([2bd7f7b](https://github.com/dcc-mcp/dcc-mcp-blender/commit/2bd7f7b18c5231824ef5dc1bbb8d4c87c4a1b76f))


### Documentation

* add stylized swing reconstruction showcase ([db1469d](https://github.com/dcc-mcp/dcc-mcp-blender/commit/db1469d796027175e4dfb4fd388c807091fa8751))

## [0.2.1](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.2.0...v0.2.1) (2026-08-13)


### Bug Fixes

* harden Blender extension runtime lifecycle ([#181](https://github.com/dcc-mcp/dcc-mcp-blender/issues/181)) ([e9f7ac8](https://github.com/dcc-mcp/dcc-mcp-blender/commit/e9f7ac84203c3447fc4c8657c599e2d4a717023f))

## [0.2.0](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.1.43...v0.2.0) (2026-08-12)


### ⚠ BREAKING CHANGES

* migrate UI Control to dcc-cua 0.4.0 ([#179](https://github.com/dcc-mcp/dcc-mcp-blender/issues/179))

### Features

* migrate UI Control to dcc-cua 0.4.0 ([#179](https://github.com/dcc-mcp/dcc-mcp-blender/issues/179)) ([7b66034](https://github.com/dcc-mcp/dcc-mcp-blender/commit/7b66034ee7de489f3b91c2b50806f1b14ae8305b))

## [0.1.43](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.1.42...v0.1.43) (2026-08-05)


### Features

* add ocio turntable controls ([a93c989](https://github.com/dcc-mcp/dcc-mcp-blender/commit/a93c9897e517733026b024c76f30e3cdb5a92f46))


### Bug Fixes

* prepare Blender Extensions distribution ([4c0887b](https://github.com/dcc-mcp/dcc-mcp-blender/commit/4c0887bdb5e8b94b7780bf2db4f3af3dbf9ca0f5))
* preserve native lookdev animation curves ([bdf0636](https://github.com/dcc-mcp/dcc-mcp-blender/commit/bdf0636cea6e4e589274e103d6d9c3e21aae19d2))

## [0.1.42](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.1.41...v0.1.42) (2026-07-27)


### Bug Fixes

* preserve MCP dispatcher timer after new_scene factory reset ([62db4e8](https://github.com/dcc-mcp/dcc-mcp-blender/commit/62db4e86fcb122bf6b243ec6ea7063ff579b349b)), closes [#133](https://github.com/dcc-mcp/dcc-mcp-blender/issues/133)

## [0.1.41](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.1.40...v0.1.41) (2026-07-24)


### Features

* **blender:** add unified menu structure with Copy Instance ID, Server Info, and About ([fb6ef6f](https://github.com/dcc-mcp/dcc-mcp-blender/commit/fb6ef6f9cead58f72e3dee32c91e744b5036e2fd))


### Bug Fixes

* **blender:** remove extraneous f-string prefix causing ruff F541 lint failure ([3222c7c](https://github.com/dcc-mcp/dcc-mcp-blender/commit/3222c7c5e9bdb9be0069627bf103fe231d3fb880))

## [0.1.40](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.1.39...v0.1.40) (2026-07-23)


### Bug Fixes

* apply ruff format to packaging/assemble_zip.py ([744f983](https://github.com/dcc-mcp/dcc-mcp-blender/commit/744f9834c0b06e87a7401adb5871b9e06a172116))
* reject retired capture helper bundles ([22073de](https://github.com/dcc-mcp/dcc-mcp-blender/commit/22073deb30c5bdb9f153daa5f58eae9484cb0c18))

## [0.1.39](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.1.38...v0.1.39) (2026-07-19)


### Features

* add animated HDRI LookDev controls ([#164](https://github.com/dcc-mcp/dcc-mcp-blender/issues/164)) ([866d36b](https://github.com/dcc-mcp/dcc-mcp-blender/commit/866d36b66b26ae8c059f730ef3aa82b768f09095))

## [0.1.38](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.1.37...v0.1.38) (2026-07-19)


### Features

* add Blender particle render controls and rain LookDev showcase ([#160](https://github.com/dcc-mcp/dcc-mcp-blender/issues/160)) ([b357a6b](https://github.com/dcc-mcp/dcc-mcp-blender/commit/b357a6b45c9178be91c283066637ec53142a94f3))


### Documentation

* align agent workflow and branding ([7f183f2](https://github.com/dcc-mcp/dcc-mcp-blender/commit/7f183f211bf0b86a11cd39c24061d9a2abb6b003))
* document CLI install and updates ([fb53658](https://github.com/dcc-mcp/dcc-mcp-blender/commit/fb53658fda4b3f82e75d55a43c70582aca897b79))

## [0.1.37](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.1.36...v0.1.37) (2026-07-18)


### Documentation

* feature cinematic galaxy showcase ([#155](https://github.com/dcc-mcp/dcc-mcp-blender/issues/155)) ([ad2b408](https://github.com/dcc-mcp/dcc-mcp-blender/commit/ad2b408496b04f389add8f7df65d4ffb3d123cdb))
* feature final Blender galaxy showcase ([f9f5dbb](https://github.com/dcc-mcp/dcc-mcp-blender/commit/f9f5dbb05d79955ab95ea808c546213e9eecd42a))
* refine cinematic galaxy showcase ([#157](https://github.com/dcc-mcp/dcc-mcp-blender/issues/157)) ([6e1dd22](https://github.com/dcc-mcp/dcc-mcp-blender/commit/6e1dd22a7804e28424679eb086593d2297286c02))
* remove six-DCC showcase ([#158](https://github.com/dcc-mcp/dcc-mcp-blender/issues/158)) ([a0c9070](https://github.com/dcc-mcp/dcc-mcp-blender/commit/a0c9070a26d7a440c249b8ab611d385621a1dc87))

## [0.1.36](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.1.35...v0.1.36) (2026-07-17)


### Bug Fixes

* **physics:** activate objects through view layer ([#153](https://github.com/dcc-mcp/dcc-mcp-blender/issues/153)) ([927fc18](https://github.com/dcc-mcp/dcc-mcp-blender/commit/927fc18bdaf198b16a4c1097d93a3312f68713b7))

## [0.1.35](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.1.34...v0.1.35) (2026-07-16)


### Bug Fixes

* use OS-assigned MCP instance ports ([#151](https://github.com/dcc-mcp/dcc-mcp-blender/issues/151)) ([030c17f](https://github.com/dcc-mcp/dcc-mcp-blender/commit/030c17faa4458c3e4463f0b17c6ed450bf69200d))

## [0.1.34](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.1.33...v0.1.34) (2026-07-16)


### Features

* add observable Blender render jobs ([#150](https://github.com/dcc-mcp/dcc-mcp-blender/issues/150)) ([c42a319](https://github.com/dcc-mcp/dcc-mcp-blender/commit/c42a3194274064940a4bfe9ee1075ae53f76dc8a))
* configure Blender view-layer render passes ([#148](https://github.com/dcc-mcp/dcc-mcp-blender/issues/148)) ([be979df](https://github.com/dcc-mcp/dcc-mcp-blender/commit/be979dfbd80c691ea09cc3152fbe60772a048d3b))

## [0.1.33](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.1.32...v0.1.33) (2026-07-16)


### Bug Fixes

* enforce core gate in addon entry ([#146](https://github.com/dcc-mcp/dcc-mcp-blender/issues/146)) ([546e48e](https://github.com/dcc-mcp/dcc-mcp-blender/commit/546e48e42e12090a36eaff1b7aca4f7294173406))

## [0.1.32](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.1.31...v0.1.32) (2026-07-16)


### Bug Fixes

* reject incompatible preloaded core ([#144](https://github.com/dcc-mcp/dcc-mcp-blender/issues/144)) ([9f82863](https://github.com/dcc-mcp/dcc-mcp-blender/commit/9f8286379e7f281a9b6504d060bfc2668185970c))

## [0.1.31](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.1.30...v0.1.31) (2026-07-16)


### Bug Fixes

* **addon:** skip autostart in render workers ([#142](https://github.com/dcc-mcp/dcc-mcp-blender/issues/142)) ([a792d6d](https://github.com/dcc-mcp/dcc-mcp-blender/commit/a792d6d1c55cff51655b2d662be67b5d8a76cf71))

## [0.1.30](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.1.29...v0.1.30) (2026-07-15)


### Features

* add extension package installation ([9052c4b](https://github.com/dcc-mcp/dcc-mcp-blender/commit/9052c4b2d69297c776f6f1ac7f842f3b1feaa81e))

## [0.1.29](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.1.28...v0.1.29) (2026-07-14)


### Bug Fixes

* preserve supported USD import options ([#138](https://github.com/dcc-mcp/dcc-mcp-blender/issues/138)) ([b3883a8](https://github.com/dcc-mcp/dcc-mcp-blender/commit/b3883a8b2bcb4547fc971ea50ea04de2ac4bf174))

## [0.1.28](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.1.27...v0.1.28) (2026-07-14)


### Bug Fixes

* publish scripting and render tool schemas ([#136](https://github.com/dcc-mcp/dcc-mcp-blender/issues/136)) ([bb48275](https://github.com/dcc-mcp/dcc-mcp-blender/commit/bb48275d59b0683394095b4b0e36ee89f5e6e6e0))

## [0.1.27](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.1.26...v0.1.27) (2026-07-13)


### Features

* add typed Alembic import ([#134](https://github.com/dcc-mcp/dcc-mcp-blender/issues/134)) ([f51193c](https://github.com/dcc-mcp/dcc-mcp-blender/commit/f51193c44157324dd622accfcd2f64756c8288ab))

## [0.1.26](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.1.25...v0.1.26) (2026-07-12)


### Documentation

* add six dcc production showcase ([#130](https://github.com/dcc-mcp/dcc-mcp-blender/issues/130)) ([afa19ca](https://github.com/dcc-mcp/dcc-mcp-blender/commit/afa19ca14bf14dc24e0c049a351c9e6da52ef5fd))
* simplify interchange showcase wording ([#132](https://github.com/dcc-mcp/dcc-mcp-blender/issues/132)) ([c3ab331](https://github.com/dcc-mcp/dcc-mcp-blender/commit/c3ab331f72b8ba3980248992058bbca20c41322a))

## [0.1.25](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.1.24...v0.1.25) (2026-07-11)


### Bug Fixes

* define object schema and launcher ports ([cadff62](https://github.com/dcc-mcp/dcc-mcp-blender/commit/cadff62e3df4682c6ba90d5ba7505b63957bd185))

## [0.1.24](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.1.23...v0.1.24) (2026-07-10)


### Bug Fixes

* import gltf asset descriptors ([#126](https://github.com/dcc-mcp/dcc-mcp-blender/issues/126)) ([bc1f91b](https://github.com/dcc-mcp/dcc-mcp-blender/commit/bc1f91b2aa954891599a4fba1b9b09185c1547c2))

## [0.1.23](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.1.22...v0.1.23) (2026-07-08)


### Bug Fixes

* align Blender addon bundled core version ([b4f35eb](https://github.com/dcc-mcp/dcc-mcp-blender/commit/b4f35ebf969776d074131053fcb2dea2cea88ed3))

## [0.1.22](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.1.21...v0.1.22) (2026-06-30)


### Features

* add _env module and dispatcher module for Blender MCP server ([49a5866](https://github.com/dcc-mcp/dcc-mcp-blender/commit/49a586624b42dd7e2fe8b4d94cc0878ede640130))
* add blender asset validation pipeline tools ([#55](https://github.com/dcc-mcp/dcc-mcp-blender/issues/55)) ([f47b1ce](https://github.com/dcc-mcp/dcc-mcp-blender/commit/f47b1cea673d3fe5f55bb08c73573773b1830081))
* add blender dev diagnostic tools ([df1b2d8](https://github.com/dcc-mcp/dcc-mcp-blender/commit/df1b2d81a90df76496424cc1425a73cad337d557))
* add blender interchange export tools ([92adaa5](https://github.com/dcc-mcp/dcc-mcp-blender/commit/92adaa564f2da2346b9905eab37ffd2ebbb48d7a))
* add blender light rig environment tools ([8bd5140](https://github.com/dcc-mcp/dcc-mcp-blender/commit/8bd5140c2c81ebc6c2b2cb258e099011401532ff))
* add blender material library bake tools ([#56](https://github.com/dcc-mcp/dcc-mcp-blender/issues/56)) ([84e8e3e](https://github.com/dcc-mcp/dcc-mcp-blender/commit/84e8e3e109b1f732e3968679c8d196eaed1bfad1))
* add blender mesh and scene operations ([e27aa3a](https://github.com/dcc-mcp/dcc-mcp-blender/commit/e27aa3a1133cd4b1f676a4f5036f836c093c51e4))
* add blender rigging and pose operations ([459625f](https://github.com/dcc-mcp/dcc-mcp-blender/commit/459625fea1a562d93076c400009560d489300a49))
* add blender uv operations skill ([f7c4249](https://github.com/dcc-mcp/dcc-mcp-blender/commit/f7c424917683565fc393f2b89a62945b3369850c))
* add blender-dev-build-link-core-win (align with Maya) ([49bb005](https://github.com/dcc-mcp/dcc-mcp-blender/commit/49bb005c8331e5aa2af12edb53063f90a98d18f7))
* add blender-render-farm skill with Deadline and Flamenco support ([30b40f5](https://github.com/dcc-mcp/dcc-mcp-blender/commit/30b40f5914d59b88bd094cbc08e479cded33d384))
* add justfile and tools for local Blender development ([8f61e54](https://github.com/dcc-mcp/dcc-mcp-blender/commit/8f61e545d53236d76e6f2720dd32ff19874299c3))
* add latest dcc-mcp-core integrations and agent install skill ([0d33d1d](https://github.com/dcc-mcp/dcc-mcp-blender/commit/0d33d1d90fef6d407bd3d5e9568fed058822402d))
* align addon packaging with core 0.17.5 ([66f565a](https://github.com/dcc-mcp/dcc-mcp-blender/commit/66f565adc53cdc9f3ed9538697f49d8febc074d3))
* align with dcc-mcp-core 0.17.2 API (add diagnostics/execution options) ([d4d062c](https://github.com/dcc-mcp/dcc-mcp-blender/commit/d4d062c68337d542fbbac52113e0562789c4bf5f))
* **blender:** bump dcc-mcp-core floor to &gt;=0.18.2 (PIP-571) ([929748d](https://github.com/dcc-mcp/dcc-mcp-blender/commit/929748d2cfd6f363618372833eabc6b09fef6708))
* expand Blender host skills and release flow ([acc01f5](https://github.com/dcc-mcp/dcc-mcp-blender/commit/acc01f5126b6f4fd8968a4b22d44fc4d480bf5b0))
* expand blender mcp skills ([b9677e9](https://github.com/dcc-mcp/dcc-mcp-blender/commit/b9677e9332001e35886ee884addef1112698bac7))
* expand blender node graph tools ([378ea57](https://github.com/dcc-mcp/dcc-mcp-blender/commit/378ea5748d9459654953a356aac136a806d02e7c))
* expand blender simulation physics tools ([26c8c70](https://github.com/dcc-mcp/dcc-mcp-blender/commit/26c8c7037e01b9f2924fa653ae197c5f5620fc3b))
* initial project setup for dcc-mcp-blender ([82382d8](https://github.com/dcc-mcp/dcc-mcp-blender/commit/82382d8d21682a1c4f829dc9b91d0cdf89ecdaa7))
* migrate repo references from loonghao to dcc-mcp org ([40851fe](https://github.com/dcc-mcp/dcc-mcp-blender/commit/40851fe64e722184e67b70c7a10b3459d5cfedbb))
* update core integrations alignment with core-0.17.47 ([d324dcc](https://github.com/dcc-mcp/dcc-mcp-blender/commit/d324dcc7f931caff55c13f8f58cad807864c7cc0))
* upgrade to dcc-mcp-core v0.12.24 — progressive loading, multi-instance gateway, more Blender E2E versions ([#6](https://github.com/dcc-mcp/dcc-mcp-blender/issues/6)) ([bde0a6b](https://github.com/dcc-mcp/dcc-mcp-blender/commit/bde0a6b604d4cc5fcb15a7cd8b9705ecd1b04adc))


### Bug Fixes

* add blender callable dispatcher ([13f4cfe](https://github.com/dcc-mcp/dcc-mcp-blender/commit/13f4cfe6b243843c6b6b290a20c43ee91fbd5f09))
* add custom release-please updater for bl_info version tuple ([93eb39d](https://github.com/dcc-mcp/dcc-mcp-blender/commit/93eb39daed258f444a6b989aff0272e8fdaf1399))
* add release-please version marker to packaging entry for auto-sync ([dbc6c52](https://github.com/dcc-mcp/dcc-mcp-blender/commit/dbc6c527dab85ba1559b9098193d6397f6beb6af))
* align bl_info version to 0.1.5 in addon entry and tests ([7fb86ae](https://github.com/dcc-mcp/dcc-mcp-blender/commit/7fb86ae1c59bfb6a470570797f5c169df6988d36))
* align blender dispatcher with core pump ([c7ee2dc](https://github.com/dcc-mcp/dcc-mcp-blender/commit/c7ee2dce73c94778fee9ddb6294974d0df2d316b))
* apply ruff format to packaging/addon_entry/__init__.py ([e4297e9](https://github.com/dcc-mcp/dcc-mcp-blender/commit/e4297e917aeef3d6d3e4c42dcd9772650a206891))
* **ci:** add blender_manifest.toml and __version__.py to release PR allowed files ([87a8117](https://github.com/dcc-mcp/dcc-mcp-blender/commit/87a8117779aa12117155db44a4a416745c3c54bb))
* **ci:** add E2E tests and fix Windows/macOS CI issues ([#3](https://github.com/dcc-mcp/dcc-mcp-blender/issues/3)) ([9237ab3](https://github.com/dcc-mcp/dcc-mcp-blender/commit/9237ab32c2323e9b1909bb11a3c9214393a62c49))
* **ci:** add shell: bash for release zip step + add Python 3.7 support ([#4](https://github.com/dcc-mcp/dcc-mcp-blender/issues/4)) ([9850e0d](https://github.com/dcc-mcp/dcc-mcp-blender/commit/9850e0d735d09f11b7e3c64ce45da6b18e393e1d))
* **ci:** isolate workflow_dispatch from push concurrency in release workflow ([#74](https://github.com/dcc-mcp/dcc-mcp-blender/issues/74)) ([b583cef](https://github.com/dcc-mcp/dcc-mcp-blender/commit/b583cef4842943ca8dc6c72c4306c1e762088b4c))
* **ci:** remove github.token fallback from release-please token ([fa5e565](https://github.com/dcc-mcp/dcc-mcp-blender/commit/fa5e56535aad7e5cfe4ab059b36d9fc3f3043575))
* **ci:** resolve all CI failures on main ([a3e7baf](https://github.com/dcc-mcp/dcc-mcp-blender/commit/a3e7baf458a02c7ce3a1f035966213311c0dd745))
* export obj without ui context ([5961b11](https://github.com/dcc-mcp/dcc-mcp-blender/commit/5961b11c6dc748192134ce7ce8a15fe1a96a62e5))
* GUI add-on Extension install readiness + docs + metadata uplift (GH [#59](https://github.com/dcc-mcp/dcc-mcp-blender/issues/59)-[#62](https://github.com/dcc-mcp/dcc-mcp-blender/issues/62)) ([2ef083f](https://github.com/dcc-mcp/dcc-mcp-blender/commit/2ef083f5aad84de028158b022a682e373b84f728))
* **host:** wire real main-thread dispatcher and manage its lifecycle ([#121](https://github.com/dcc-mcp/dcc-mcp-blender/issues/121)) ([822c2c5](https://github.com/dcc-mcp/dcc-mcp-blender/commit/822c2c562bfc53a08c16426aff05bc50842baa34))
* keep Setup Python for Windows DLLs step at 3.11 ([542bf3f](https://github.com/dcc-mcp/dcc-mcp-blender/commit/542bf3fd67e6fc7e1309e2aeab2cb87059dc2f02))
* migrate blender skills metadata schema ([7833af9](https://github.com/dcc-mcp/dcc-mcp-blender/commit/7833af91dcf94b55c8d1649d61f0ae0c879d0dd5))
* recover main from v0.1.21 ([c44d142](https://github.com/dcc-mcp/dcc-mcp-blender/commit/c44d1422f3f35839db481a3421cc07b47e872123))
* **release-please:** fix $1-digit ambiguity in version tuple updater ([a14bdea](https://github.com/dcc-mcp/dcc-mcp-blender/commit/a14bdea234ce845f9b4a0b879ebd7cb2389c98fd))
* reorder imports in test_agent_instruction_files.py for Ruff I001 ([1bfefeb](https://github.com/dcc-mcp/dcc-mcp-blender/commit/1bfefebdb824eeeb8ffd453784cc6d1053029c4c))
* repair blender addon startup ([f11ffeb](https://github.com/dcc-mcp/dcc-mcp-blender/commit/f11ffeb3e9892f337f1833c9b01e051e2b87af5d))
* resolve active object in headless blender ([977c661](https://github.com/dcc-mcp/dcc-mcp-blender/commit/977c66154040651c58ff49f67d87607eb4c8cf1b))
* sync bl_info version to 0.1.6 to match release-please bump ([49a8099](https://github.com/dcc-mcp/dcc-mcp-blender/commit/49a809948ec1e1945297a1c1a800d5947398329c))
* update assemble_zip regex to handle multi-line bl_info version tuple ([91a6e46](https://github.com/dcc-mcp/dcc-mcp-blender/commit/91a6e46fd94e73264afb9e46543cc799d67cebdc))
* update test version assertions to match 0.1.6 release-please bump ([2bde418](https://github.com/dcc-mcp/dcc-mcp-blender/commit/2bde4182f70d54f23f9f31b0909e8f4d55311b9e))
* update version references to dcc-mcp-core 0.18.9 ([3a59781](https://github.com/dcc-mcp/dcc-mcp-blender/commit/3a5978144bd1ad576118a3ea47a9d59bd14ee1db))
* use dynamic version in addon packaging tests instead of hardcoded value ([10b67e5](https://github.com/dcc-mcp/dcc-mcp-blender/commit/10b67e5eda9c51385f1456829d57e69fcf627acb))
* use release-please built-in markers for bl_info version tuple ([b99dbc6](https://github.com/dcc-mcp/dcc-mcp-blender/commit/b99dbc64f17531c0889f9842a11814caf7a017c0))


### Code Refactoring

* inherit DccServerBase from dcc-mcp-core, upgrade to &gt;=0.12.29 ([#10](https://github.com/dcc-mcp/dcc-mcp-blender/issues/10)) ([4c4e571](https://github.com/dcc-mcp/dcc-mcp-blender/commit/4c4e571aa2f77e8f8ccd0827dee6318d0d1f48a9))
* simplify blender dispatcher with core interfaces ([41c18d2](https://github.com/dcc-mcp/dcc-mcp-blender/commit/41c18d201eaf7a50030bd5b8de5baf5e55c15050))


### Documentation

* add blender skills index ([bc1501f](https://github.com/dcc-mcp/dcc-mcp-blender/commit/bc1501fafdef5f7690a9e91549e74ad1f4625582))

## [0.1.21](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.1.20...v0.1.21) (2026-06-24)


### Documentation

* add AGENTS.md, CLAUDE.md, GEMINI.md, and llms.txt ([ff3afad](https://github.com/dcc-mcp/dcc-mcp-blender/commit/ff3afad887f28bee231612e0f2069a26026206ae))

## [0.1.20](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.1.19...v0.1.20) (2026-06-24)


### Features

* add _env module and dispatcher module for Blender MCP server ([49a5866](https://github.com/dcc-mcp/dcc-mcp-blender/commit/49a586624b42dd7e2fe8b4d94cc0878ede640130))
* add blender asset validation pipeline tools ([#55](https://github.com/dcc-mcp/dcc-mcp-blender/issues/55)) ([f47b1ce](https://github.com/dcc-mcp/dcc-mcp-blender/commit/f47b1cea673d3fe5f55bb08c73573773b1830081))
* add blender dev diagnostic tools ([df1b2d8](https://github.com/dcc-mcp/dcc-mcp-blender/commit/df1b2d81a90df76496424cc1425a73cad337d557))
* add blender interchange export tools ([92adaa5](https://github.com/dcc-mcp/dcc-mcp-blender/commit/92adaa564f2da2346b9905eab37ffd2ebbb48d7a))
* add blender light rig environment tools ([8bd5140](https://github.com/dcc-mcp/dcc-mcp-blender/commit/8bd5140c2c81ebc6c2b2cb258e099011401532ff))
* add blender material library bake tools ([#56](https://github.com/dcc-mcp/dcc-mcp-blender/issues/56)) ([84e8e3e](https://github.com/dcc-mcp/dcc-mcp-blender/commit/84e8e3e109b1f732e3968679c8d196eaed1bfad1))
* add blender mesh and scene operations ([e27aa3a](https://github.com/dcc-mcp/dcc-mcp-blender/commit/e27aa3a1133cd4b1f676a4f5036f836c093c51e4))
* add blender rigging and pose operations ([459625f](https://github.com/dcc-mcp/dcc-mcp-blender/commit/459625fea1a562d93076c400009560d489300a49))
* add blender uv operations skill ([f7c4249](https://github.com/dcc-mcp/dcc-mcp-blender/commit/f7c424917683565fc393f2b89a62945b3369850c))
* add blender-attributes, blender-node-graph, blender-scene-assembly skills ([42a92bf](https://github.com/dcc-mcp/dcc-mcp-blender/commit/42a92bfa90dd331c6517f1d0aacefac256eace6e))
* add blender-dev-build-link-core-win (align with Maya) ([49bb005](https://github.com/dcc-mcp/dcc-mcp-blender/commit/49bb005c8331e5aa2af12edb53063f90a98d18f7))
* add blender-expressions skill and enhance blender-physics parity with Maya ([#109](https://github.com/dcc-mcp/dcc-mcp-blender/issues/109)) ([056fb02](https://github.com/dcc-mcp/dcc-mcp-blender/commit/056fb023f3952195d88d1b175198e6392ba44f58))
* add blender-import-to-scene skill for cross-DCC asset import (PIP-1833) ([5350b47](https://github.com/dcc-mcp/dcc-mcp-blender/commit/5350b47a69062f545a42c4c6a5415c434119d4b8))
* add blender-render-farm skill with Deadline and Flamenco support ([30b40f5](https://github.com/dcc-mcp/dcc-mcp-blender/commit/30b40f5914d59b88bd094cbc08e479cded33d384))
* add justfile and tools for local Blender development ([8f61e54](https://github.com/dcc-mcp/dcc-mcp-blender/commit/8f61e545d53236d76e6f2720dd32ff19874299c3))
* add latest dcc-mcp-core integrations and agent install skill ([0d33d1d](https://github.com/dcc-mcp/dcc-mcp-blender/commit/0d33d1d90fef6d407bd3d5e9568fed058822402d))
* align addon packaging with core 0.17.5 ([66f565a](https://github.com/dcc-mcp/dcc-mcp-blender/commit/66f565adc53cdc9f3ed9538697f49d8febc074d3))
* align with dcc-mcp-core 0.17.2 API (add diagnostics/execution options) ([d4d062c](https://github.com/dcc-mcp/dcc-mcp-blender/commit/d4d062c68337d542fbbac52113e0562789c4bf5f))
* **asset-source:** implement blender-asset-source skill for asset import pipeline ([fece069](https://github.com/dcc-mcp/dcc-mcp-blender/commit/fece0698abb0db5ce9fe50f14d81b534b76399c3))
* **blender:** bump dcc-mcp-core floor to &gt;=0.18.2 (PIP-571) ([929748d](https://github.com/dcc-mcp/dcc-mcp-blender/commit/929748d2cfd6f363618372833eabc6b09fef6708))
* expand Blender host skills and release flow ([acc01f5](https://github.com/dcc-mcp/dcc-mcp-blender/commit/acc01f5126b6f4fd8968a4b22d44fc4d480bf5b0))
* expand blender mcp skills ([b9677e9](https://github.com/dcc-mcp/dcc-mcp-blender/commit/b9677e9332001e35886ee884addef1112698bac7))
* expand blender node graph tools ([378ea57](https://github.com/dcc-mcp/dcc-mcp-blender/commit/378ea5748d9459654953a356aac136a806d02e7c))
* expand blender simulation physics tools ([26c8c70](https://github.com/dcc-mcp/dcc-mcp-blender/commit/26c8c7037e01b9f2924fa653ae197c5f5620fc3b))
* initial project setup for dcc-mcp-blender ([82382d8](https://github.com/dcc-mcp/dcc-mcp-blender/commit/82382d8d21682a1c4f829dc9b91d0cdf89ecdaa7))
* migrate repo references from loonghao to dcc-mcp org ([40851fe](https://github.com/dcc-mcp/dcc-mcp-blender/commit/40851fe64e722184e67b70c7a10b3459d5cfedbb))
* update core integrations alignment with core-0.17.47 ([d324dcc](https://github.com/dcc-mcp/dcc-mcp-blender/commit/d324dcc7f931caff55c13f8f58cad807864c7cc0))
* upgrade to dcc-mcp-core v0.12.24 — progressive loading, multi-instance gateway, more Blender E2E versions ([#6](https://github.com/dcc-mcp/dcc-mcp-blender/issues/6)) ([bde0a6b](https://github.com/dcc-mcp/dcc-mcp-blender/commit/bde0a6b604d4cc5fcb15a7cd8b9705ecd1b04adc))


### Bug Fixes

* add blender callable dispatcher ([13f4cfe](https://github.com/dcc-mcp/dcc-mcp-blender/commit/13f4cfe6b243843c6b6b290a20c43ee91fbd5f09))
* add custom release-please updater for bl_info version tuple ([93eb39d](https://github.com/dcc-mcp/dcc-mcp-blender/commit/93eb39daed258f444a6b989aff0272e8fdaf1399))
* add release-please version marker to packaging entry for auto-sync ([dbc6c52](https://github.com/dcc-mcp/dcc-mcp-blender/commit/dbc6c527dab85ba1559b9098193d6397f6beb6af))
* address Linus review — dead code, duplicate refresh, truncated flag ([b3a2a84](https://github.com/dcc-mcp/dcc-mcp-blender/commit/b3a2a84dc9d2b1c0507090a164215310240b608a))
* align bl_info version to 0.1.5 in addon entry and tests ([7fb86ae](https://github.com/dcc-mcp/dcc-mcp-blender/commit/7fb86ae1c59bfb6a470570797f5c169df6988d36))
* align blender dispatcher with core pump ([c7ee2dc](https://github.com/dcc-mcp/dcc-mcp-blender/commit/c7ee2dce73c94778fee9ddb6294974d0df2d316b))
* apply ruff format to packaging/addon_entry/__init__.py ([e4297e9](https://github.com/dcc-mcp/dcc-mcp-blender/commit/e4297e917aeef3d6d3e4c42dcd9772650a206891))
* **ci:** add blender_manifest.toml and __version__.py to release PR allowed files ([87a8117](https://github.com/dcc-mcp/dcc-mcp-blender/commit/87a8117779aa12117155db44a4a416745c3c54bb))
* **ci:** add E2E tests and fix Windows/macOS CI issues ([#3](https://github.com/dcc-mcp/dcc-mcp-blender/issues/3)) ([9237ab3](https://github.com/dcc-mcp/dcc-mcp-blender/commit/9237ab32c2323e9b1909bb11a3c9214393a62c49))
* **ci:** add shell: bash for release zip step + add Python 3.7 support ([#4](https://github.com/dcc-mcp/dcc-mcp-blender/issues/4)) ([9850e0d](https://github.com/dcc-mcp/dcc-mcp-blender/commit/9850e0d735d09f11b7e3c64ce45da6b18e393e1d))
* **ci:** extend libuv crash skip to Blender 4.4.3 on Windows ([2642a06](https://github.com/dcc-mcp/dcc-mcp-blender/commit/2642a06adc3252a935db50811b5a7508efe331cc))
* **ci:** isolate workflow_dispatch from push concurrency in release workflow ([#74](https://github.com/dcc-mcp/dcc-mcp-blender/issues/74)) ([b583cef](https://github.com/dcc-mcp/dcc-mcp-blender/commit/b583cef4842943ca8dc6c72c4306c1e762088b4c))
* **ci:** pre-install mcporter globally to avoid intermittent npx exit 127 on Windows ([c75bf97](https://github.com/dcc-mcp/dcc-mcp-blender/commit/c75bf97727b701d936147ae8bb4cff5c62a5894b))
* **ci:** remove github.token fallback from release-please token ([fa5e565](https://github.com/dcc-mcp/dcc-mcp-blender/commit/fa5e56535aad7e5cfe4ab059b36d9fc3f3043575))
* **ci:** resolve all CI failures on main ([a3e7baf](https://github.com/dcc-mcp/dcc-mcp-blender/commit/a3e7baf458a02c7ce3a1f035966213311c0dd745))
* export obj without ui context ([5961b11](https://github.com/dcc-mcp/dcc-mcp-blender/commit/5961b11c6dc748192134ce7ce8a15fe1a96a62e5))
* GUI add-on Extension install readiness + docs + metadata uplift (GH [#59](https://github.com/dcc-mcp/dcc-mcp-blender/issues/59)-[#62](https://github.com/dcc-mcp/dcc-mcp-blender/issues/62)) ([2ef083f](https://github.com/dcc-mcp/dcc-mcp-blender/commit/2ef083f5aad84de028158b022a682e373b84f728))
* keep Setup Python for Windows DLLs step at 3.11 ([542bf3f](https://github.com/dcc-mcp/dcc-mcp-blender/commit/542bf3fd67e6fc7e1309e2aeab2cb87059dc2f02))
* migrate blender skills metadata schema ([7833af9](https://github.com/dcc-mcp/dcc-mcp-blender/commit/7833af91dcf94b55c8d1649d61f0ae0c879d0dd5))
* **release-please:** fix $1-digit ambiguity in version tuple updater ([a14bdea](https://github.com/dcc-mcp/dcc-mcp-blender/commit/a14bdea234ce845f9b4a0b879ebd7cb2389c98fd))
* reorder imports in test_agent_instruction_files.py for Ruff I001 ([1bfefeb](https://github.com/dcc-mcp/dcc-mcp-blender/commit/1bfefebdb824eeeb8ffd453784cc6d1053029c4c))
* repair blender addon startup ([f11ffeb](https://github.com/dcc-mcp/dcc-mcp-blender/commit/f11ffeb3e9892f337f1833c9b01e051e2b87af5d))
* resolve active object in headless blender ([977c661](https://github.com/dcc-mcp/dcc-mcp-blender/commit/977c66154040651c58ff49f67d87607eb4c8cf1b))
* sync bl_info version to 0.1.6 to match release-please bump ([49a8099](https://github.com/dcc-mcp/dcc-mcp-blender/commit/49a809948ec1e1945297a1c1a800d5947398329c))
* update assemble_zip regex to handle multi-line bl_info version tuple ([91a6e46](https://github.com/dcc-mcp/dcc-mcp-blender/commit/91a6e46fd94e73264afb9e46543cc799d67cebdc))
* update test version assertions to match 0.1.6 release-please bump ([2bde418](https://github.com/dcc-mcp/dcc-mcp-blender/commit/2bde4182f70d54f23f9f31b0909e8f4d55311b9e))
* update version references to dcc-mcp-core 0.18.9 ([3a59781](https://github.com/dcc-mcp/dcc-mcp-blender/commit/3a5978144bd1ad576118a3ea47a9d59bd14ee1db))
* use dynamic version in addon packaging tests instead of hardcoded value ([10b67e5](https://github.com/dcc-mcp/dcc-mcp-blender/commit/10b67e5eda9c51385f1456829d57e69fcf627acb))
* use release-please built-in markers for bl_info version tuple ([b99dbc6](https://github.com/dcc-mcp/dcc-mcp-blender/commit/b99dbc64f17531c0889f9842a11814caf7a017c0))


### Code Refactoring

* inherit DccServerBase from dcc-mcp-core, upgrade to &gt;=0.12.29 ([#10](https://github.com/dcc-mcp/dcc-mcp-blender/issues/10)) ([4c4e571](https://github.com/dcc-mcp/dcc-mcp-blender/commit/4c4e571aa2f77e8f8ccd0827dee6318d0d1f48a9))
* simplify blender dispatcher with core interfaces ([41c18d2](https://github.com/dcc-mcp/dcc-mcp-blender/commit/41c18d201eaf7a50030bd5b8de5baf5e55c15050))


### Documentation

* add blender skills index ([bc1501f](https://github.com/dcc-mcp/dcc-mcp-blender/commit/bc1501fafdef5f7690a9e91549e74ad1f4625582))
* add blender-import-to-scene skill to tools table ([#99](https://github.com/dcc-mcp/dcc-mcp-blender/issues/99)) ([6418444](https://github.com/dcc-mcp/dcc-mcp-blender/commit/64184445e589b8a742ccdc637b589a34b5c64a9c))
* sync README with actual env vars, diagram count, and missing tool listings ([3ad1af6](https://github.com/dcc-mcp/dcc-mcp-blender/commit/3ad1af6547b5fb28fdae82324ea316ef3af38029))

## [0.1.19](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.1.18...v0.1.19) (2026-06-23)


### Features

* add _env module and dispatcher module for Blender MCP server ([49a5866](https://github.com/dcc-mcp/dcc-mcp-blender/commit/49a586624b42dd7e2fe8b4d94cc0878ede640130))
* add blender asset validation pipeline tools ([#55](https://github.com/dcc-mcp/dcc-mcp-blender/issues/55)) ([f47b1ce](https://github.com/dcc-mcp/dcc-mcp-blender/commit/f47b1cea673d3fe5f55bb08c73573773b1830081))
* add blender dev diagnostic tools ([df1b2d8](https://github.com/dcc-mcp/dcc-mcp-blender/commit/df1b2d81a90df76496424cc1425a73cad337d557))
* add blender interchange export tools ([92adaa5](https://github.com/dcc-mcp/dcc-mcp-blender/commit/92adaa564f2da2346b9905eab37ffd2ebbb48d7a))
* add blender light rig environment tools ([8bd5140](https://github.com/dcc-mcp/dcc-mcp-blender/commit/8bd5140c2c81ebc6c2b2cb258e099011401532ff))
* add blender material library bake tools ([#56](https://github.com/dcc-mcp/dcc-mcp-blender/issues/56)) ([84e8e3e](https://github.com/dcc-mcp/dcc-mcp-blender/commit/84e8e3e109b1f732e3968679c8d196eaed1bfad1))
* add blender mesh and scene operations ([e27aa3a](https://github.com/dcc-mcp/dcc-mcp-blender/commit/e27aa3a1133cd4b1f676a4f5036f836c093c51e4))
* add blender rigging and pose operations ([459625f](https://github.com/dcc-mcp/dcc-mcp-blender/commit/459625fea1a562d93076c400009560d489300a49))
* add blender uv operations skill ([f7c4249](https://github.com/dcc-mcp/dcc-mcp-blender/commit/f7c424917683565fc393f2b89a62945b3369850c))
* add blender-dev-build-link-core-win (align with Maya) ([49bb005](https://github.com/dcc-mcp/dcc-mcp-blender/commit/49bb005c8331e5aa2af12edb53063f90a98d18f7))
* add blender-import-to-scene skill for cross-DCC asset import (PIP-1833) ([5350b47](https://github.com/dcc-mcp/dcc-mcp-blender/commit/5350b47a69062f545a42c4c6a5415c434119d4b8))
* add blender-render-farm skill with Deadline and Flamenco support ([30b40f5](https://github.com/dcc-mcp/dcc-mcp-blender/commit/30b40f5914d59b88bd094cbc08e479cded33d384))
* add justfile and tools for local Blender development ([8f61e54](https://github.com/dcc-mcp/dcc-mcp-blender/commit/8f61e545d53236d76e6f2720dd32ff19874299c3))
* add latest dcc-mcp-core integrations and agent install skill ([0d33d1d](https://github.com/dcc-mcp/dcc-mcp-blender/commit/0d33d1d90fef6d407bd3d5e9568fed058822402d))
* align addon packaging with core 0.17.5 ([66f565a](https://github.com/dcc-mcp/dcc-mcp-blender/commit/66f565adc53cdc9f3ed9538697f49d8febc074d3))
* align with dcc-mcp-core 0.17.2 API (add diagnostics/execution options) ([d4d062c](https://github.com/dcc-mcp/dcc-mcp-blender/commit/d4d062c68337d542fbbac52113e0562789c4bf5f))
* **asset-source:** implement blender-asset-source skill for asset import pipeline ([fece069](https://github.com/dcc-mcp/dcc-mcp-blender/commit/fece0698abb0db5ce9fe50f14d81b534b76399c3))
* **blender:** bump dcc-mcp-core floor to &gt;=0.18.2 (PIP-571) ([929748d](https://github.com/dcc-mcp/dcc-mcp-blender/commit/929748d2cfd6f363618372833eabc6b09fef6708))
* expand Blender host skills and release flow ([acc01f5](https://github.com/dcc-mcp/dcc-mcp-blender/commit/acc01f5126b6f4fd8968a4b22d44fc4d480bf5b0))
* expand blender mcp skills ([b9677e9](https://github.com/dcc-mcp/dcc-mcp-blender/commit/b9677e9332001e35886ee884addef1112698bac7))
* expand blender node graph tools ([378ea57](https://github.com/dcc-mcp/dcc-mcp-blender/commit/378ea5748d9459654953a356aac136a806d02e7c))
* expand blender simulation physics tools ([26c8c70](https://github.com/dcc-mcp/dcc-mcp-blender/commit/26c8c7037e01b9f2924fa653ae197c5f5620fc3b))
* initial project setup for dcc-mcp-blender ([82382d8](https://github.com/dcc-mcp/dcc-mcp-blender/commit/82382d8d21682a1c4f829dc9b91d0cdf89ecdaa7))
* migrate repo references from loonghao to dcc-mcp org ([40851fe](https://github.com/dcc-mcp/dcc-mcp-blender/commit/40851fe64e722184e67b70c7a10b3459d5cfedbb))
* update core integrations alignment with core-0.17.47 ([d324dcc](https://github.com/dcc-mcp/dcc-mcp-blender/commit/d324dcc7f931caff55c13f8f58cad807864c7cc0))
* upgrade to dcc-mcp-core v0.12.24 — progressive loading, multi-instance gateway, more Blender E2E versions ([#6](https://github.com/dcc-mcp/dcc-mcp-blender/issues/6)) ([bde0a6b](https://github.com/dcc-mcp/dcc-mcp-blender/commit/bde0a6b604d4cc5fcb15a7cd8b9705ecd1b04adc))


### Bug Fixes

* add blender callable dispatcher ([13f4cfe](https://github.com/dcc-mcp/dcc-mcp-blender/commit/13f4cfe6b243843c6b6b290a20c43ee91fbd5f09))
* add custom release-please updater for bl_info version tuple ([93eb39d](https://github.com/dcc-mcp/dcc-mcp-blender/commit/93eb39daed258f444a6b989aff0272e8fdaf1399))
* add release-please version marker to packaging entry for auto-sync ([dbc6c52](https://github.com/dcc-mcp/dcc-mcp-blender/commit/dbc6c527dab85ba1559b9098193d6397f6beb6af))
* address Linus review — dead code, duplicate refresh, truncated flag ([b3a2a84](https://github.com/dcc-mcp/dcc-mcp-blender/commit/b3a2a84dc9d2b1c0507090a164215310240b608a))
* align bl_info version to 0.1.5 in addon entry and tests ([7fb86ae](https://github.com/dcc-mcp/dcc-mcp-blender/commit/7fb86ae1c59bfb6a470570797f5c169df6988d36))
* align blender dispatcher with core pump ([c7ee2dc](https://github.com/dcc-mcp/dcc-mcp-blender/commit/c7ee2dce73c94778fee9ddb6294974d0df2d316b))
* apply ruff format to packaging/addon_entry/__init__.py ([e4297e9](https://github.com/dcc-mcp/dcc-mcp-blender/commit/e4297e917aeef3d6d3e4c42dcd9772650a206891))
* **ci:** add blender_manifest.toml and __version__.py to release PR allowed files ([87a8117](https://github.com/dcc-mcp/dcc-mcp-blender/commit/87a8117779aa12117155db44a4a416745c3c54bb))
* **ci:** add E2E tests and fix Windows/macOS CI issues ([#3](https://github.com/dcc-mcp/dcc-mcp-blender/issues/3)) ([9237ab3](https://github.com/dcc-mcp/dcc-mcp-blender/commit/9237ab32c2323e9b1909bb11a3c9214393a62c49))
* **ci:** add shell: bash for release zip step + add Python 3.7 support ([#4](https://github.com/dcc-mcp/dcc-mcp-blender/issues/4)) ([9850e0d](https://github.com/dcc-mcp/dcc-mcp-blender/commit/9850e0d735d09f11b7e3c64ce45da6b18e393e1d))
* **ci:** extend libuv crash skip to Blender 4.4.3 on Windows ([2642a06](https://github.com/dcc-mcp/dcc-mcp-blender/commit/2642a06adc3252a935db50811b5a7508efe331cc))
* **ci:** isolate workflow_dispatch from push concurrency in release workflow ([#74](https://github.com/dcc-mcp/dcc-mcp-blender/issues/74)) ([b583cef](https://github.com/dcc-mcp/dcc-mcp-blender/commit/b583cef4842943ca8dc6c72c4306c1e762088b4c))
* **ci:** pre-install mcporter globally to avoid intermittent npx exit 127 on Windows ([c75bf97](https://github.com/dcc-mcp/dcc-mcp-blender/commit/c75bf97727b701d936147ae8bb4cff5c62a5894b))
* **ci:** remove github.token fallback from release-please token ([fa5e565](https://github.com/dcc-mcp/dcc-mcp-blender/commit/fa5e56535aad7e5cfe4ab059b36d9fc3f3043575))
* **ci:** resolve all CI failures on main ([a3e7baf](https://github.com/dcc-mcp/dcc-mcp-blender/commit/a3e7baf458a02c7ce3a1f035966213311c0dd745))
* export obj without ui context ([5961b11](https://github.com/dcc-mcp/dcc-mcp-blender/commit/5961b11c6dc748192134ce7ce8a15fe1a96a62e5))
* GUI add-on Extension install readiness + docs + metadata uplift (GH [#59](https://github.com/dcc-mcp/dcc-mcp-blender/issues/59)-[#62](https://github.com/dcc-mcp/dcc-mcp-blender/issues/62)) ([2ef083f](https://github.com/dcc-mcp/dcc-mcp-blender/commit/2ef083f5aad84de028158b022a682e373b84f728))
* keep Setup Python for Windows DLLs step at 3.11 ([542bf3f](https://github.com/dcc-mcp/dcc-mcp-blender/commit/542bf3fd67e6fc7e1309e2aeab2cb87059dc2f02))
* migrate blender skills metadata schema ([7833af9](https://github.com/dcc-mcp/dcc-mcp-blender/commit/7833af91dcf94b55c8d1649d61f0ae0c879d0dd5))
* **release-please:** fix $1-digit ambiguity in version tuple updater ([a14bdea](https://github.com/dcc-mcp/dcc-mcp-blender/commit/a14bdea234ce845f9b4a0b879ebd7cb2389c98fd))
* reorder imports in test_agent_instruction_files.py for Ruff I001 ([1bfefeb](https://github.com/dcc-mcp/dcc-mcp-blender/commit/1bfefebdb824eeeb8ffd453784cc6d1053029c4c))
* repair blender addon startup ([f11ffeb](https://github.com/dcc-mcp/dcc-mcp-blender/commit/f11ffeb3e9892f337f1833c9b01e051e2b87af5d))
* resolve active object in headless blender ([977c661](https://github.com/dcc-mcp/dcc-mcp-blender/commit/977c66154040651c58ff49f67d87607eb4c8cf1b))
* sync bl_info version to 0.1.6 to match release-please bump ([49a8099](https://github.com/dcc-mcp/dcc-mcp-blender/commit/49a809948ec1e1945297a1c1a800d5947398329c))
* update assemble_zip regex to handle multi-line bl_info version tuple ([91a6e46](https://github.com/dcc-mcp/dcc-mcp-blender/commit/91a6e46fd94e73264afb9e46543cc799d67cebdc))
* update test version assertions to match 0.1.6 release-please bump ([2bde418](https://github.com/dcc-mcp/dcc-mcp-blender/commit/2bde4182f70d54f23f9f31b0909e8f4d55311b9e))
* update version references to dcc-mcp-core 0.18.9 ([3a59781](https://github.com/dcc-mcp/dcc-mcp-blender/commit/3a5978144bd1ad576118a3ea47a9d59bd14ee1db))
* use dynamic version in addon packaging tests instead of hardcoded value ([10b67e5](https://github.com/dcc-mcp/dcc-mcp-blender/commit/10b67e5eda9c51385f1456829d57e69fcf627acb))
* use release-please built-in markers for bl_info version tuple ([b99dbc6](https://github.com/dcc-mcp/dcc-mcp-blender/commit/b99dbc64f17531c0889f9842a11814caf7a017c0))


### Code Refactoring

* inherit DccServerBase from dcc-mcp-core, upgrade to &gt;=0.12.29 ([#10](https://github.com/dcc-mcp/dcc-mcp-blender/issues/10)) ([4c4e571](https://github.com/dcc-mcp/dcc-mcp-blender/commit/4c4e571aa2f77e8f8ccd0827dee6318d0d1f48a9))
* simplify blender dispatcher with core interfaces ([41c18d2](https://github.com/dcc-mcp/dcc-mcp-blender/commit/41c18d201eaf7a50030bd5b8de5baf5e55c15050))


### Documentation

* add blender skills index ([bc1501f](https://github.com/dcc-mcp/dcc-mcp-blender/commit/bc1501fafdef5f7690a9e91549e74ad1f4625582))
* add blender-import-to-scene skill to tools table ([#99](https://github.com/dcc-mcp/dcc-mcp-blender/issues/99)) ([6418444](https://github.com/dcc-mcp/dcc-mcp-blender/commit/64184445e589b8a742ccdc637b589a34b5c64a9c))
* sync README with actual env vars, diagram count, and missing tool listings ([3ad1af6](https://github.com/dcc-mcp/dcc-mcp-blender/commit/3ad1af6547b5fb28fdae82324ea316ef3af38029))

## [0.1.18](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.1.17...v0.1.18) (2026-06-21)


### Features

* **asset-source:** implement blender-asset-source skill for asset import pipeline ([90a6078](https://github.com/dcc-mcp/dcc-mcp-blender/commit/90a607830d32bd62bb25937d689ac89c6f2b4542))


### Bug Fixes

* address Linus review — dead code, duplicate refresh, truncated flag ([ac88171](https://github.com/dcc-mcp/dcc-mcp-blender/commit/ac88171107d34a4b0275a4eb84f9d838cfcabba5))


### Documentation

* sync README with actual env vars, diagram count, and missing tool listings ([0720887](https://github.com/dcc-mcp/dcc-mcp-blender/commit/0720887117b165621f226bfda70bad934a0c6728))

## [0.1.17](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.1.16...v0.1.17) (2026-06-19)


### Documentation

* add blender-import-to-scene skill to tools table ([#99](https://github.com/dcc-mcp/dcc-mcp-blender/issues/99)) ([d4648b8](https://github.com/dcc-mcp/dcc-mcp-blender/commit/d4648b834996b47302930b0e0e0d2fe7042ac983))

## [0.1.16](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.1.15...v0.1.16) (2026-06-19)


### Features

* add blender-import-to-scene skill for cross-DCC asset import (PIP-1833) ([7af9fcd](https://github.com/dcc-mcp/dcc-mcp-blender/commit/7af9fcd53b85374558a45bc7400c77b028c07e6d))

## [0.1.15](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.1.14...v0.1.15) (2026-06-08)


### Bug Fixes

* **ci:** extend libuv crash skip to Blender 4.4.3 on Windows ([53786a8](https://github.com/dcc-mcp/dcc-mcp-blender/commit/53786a8a2cedd01a76cc046d45a5df6eb81eb01e))

## [0.1.14](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.1.13...v0.1.14) (2026-06-08)


### Bug Fixes

* **ci:** pre-install mcporter globally to avoid intermittent npx exit 127 on Windows ([c6ff601](https://github.com/dcc-mcp/dcc-mcp-blender/commit/c6ff601d320e5ce00e1640180d49cd7138bb09ee))
* keep Setup Python for Windows DLLs step at 3.11 ([38dd7c9](https://github.com/dcc-mcp/dcc-mcp-blender/commit/38dd7c9eb57c005d53df00c7f84a2c831aead3fe))

## [0.1.13](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.1.12...v0.1.13) (2026-06-08)


### Bug Fixes

* reorder imports in test_agent_instruction_files.py for Ruff I001 ([497ab55](https://github.com/dcc-mcp/dcc-mcp-blender/commit/497ab55c10e4f6bca62991759100c47172dab9d8))

## [0.1.12](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.1.11...v0.1.12) (2026-06-07)


### Bug Fixes

* update version references to dcc-mcp-core 0.18.9 ([a801fe7](https://github.com/dcc-mcp/dcc-mcp-blender/commit/a801fe78e63a8e34153e23376fdc8b22b54a0331))

## [0.1.11](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.1.10...v0.1.11) (2026-06-07)


### Bug Fixes

* update assemble_zip regex to handle multi-line bl_info version tuple ([2f54471](https://github.com/dcc-mcp/dcc-mcp-blender/commit/2f54471eae315a62ac161aff68c0a3b2e2f3acd2))
* use release-please built-in markers for bl_info version tuple ([d1e2580](https://github.com/dcc-mcp/dcc-mcp-blender/commit/d1e2580f3ae45fac4c6756cee1cf794189b3717b))

## [0.1.10](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.1.9...v0.1.10) (2026-06-07)


### Bug Fixes

* add custom release-please updater for bl_info version tuple ([1312f49](https://github.com/dcc-mcp/dcc-mcp-blender/commit/1312f49b769d96119a6479979e72de5e3563f257))
* **ci:** add blender_manifest.toml and __version__.py to release PR allowed files ([1f18fce](https://github.com/dcc-mcp/dcc-mcp-blender/commit/1f18fceed0ca1b4ab06ad27682356583db3be494))
* **release-please:** fix $1-digit ambiguity in version tuple updater ([3499c3c](https://github.com/dcc-mcp/dcc-mcp-blender/commit/3499c3cbda6384fd0030e78cfe5b8c90fe18e84a))

## [0.1.9](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.1.8...v0.1.9) (2026-06-07)


### Bug Fixes

* **ci:** isolate workflow_dispatch from push concurrency in release workflow ([#74](https://github.com/dcc-mcp/dcc-mcp-blender/issues/74)) ([7f95128](https://github.com/dcc-mcp/dcc-mcp-blender/commit/7f95128d9668f0600ef45e260b13719c8e67bc81))
* **ci:** remove github.token fallback from release-please token ([739845f](https://github.com/dcc-mcp/dcc-mcp-blender/commit/739845f5ffa9c69d90cc604c0bed1f31c7decb6a))

## [0.1.8](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.1.7...v0.1.8) (2026-06-06)


### Features

* add blender-render-farm skill with Deadline and Flamenco support ([b9c136c](https://github.com/dcc-mcp/dcc-mcp-blender/commit/b9c136cfb6587f4080b9b199f1a72d66bad096de))

## [0.1.7](https://github.com/dcc-mcp/dcc-mcp-blender/compare/v0.1.6...v0.1.7) (2026-06-05)


### Features

* **blender:** bump dcc-mcp-core floor to &gt;=0.18.2 (PIP-571) ([a82ca5f](https://github.com/dcc-mcp/dcc-mcp-blender/commit/a82ca5f32446ea3a3af5d13dbe02fa87b12954e7))
* migrate repo references from loonghao to dcc-mcp org ([71dadfe](https://github.com/dcc-mcp/dcc-mcp-blender/commit/71dadfe0d3ea34daadefbebb3970261a0a4d8493))


### Bug Fixes

* add release-please version marker to packaging entry for auto-sync ([38c7b1a](https://github.com/dcc-mcp/dcc-mcp-blender/commit/38c7b1a0530f320feafb80835071052b068f6b76))
* apply ruff format to packaging/addon_entry/__init__.py ([4f1ab1b](https://github.com/dcc-mcp/dcc-mcp-blender/commit/4f1ab1b0b76110f5551fa7bd65e63cabdfc83e36))
* GUI add-on Extension install readiness + docs + metadata uplift (GH [#59](https://github.com/dcc-mcp/dcc-mcp-blender/issues/59)-[#62](https://github.com/dcc-mcp/dcc-mcp-blender/issues/62)) ([f58de0f](https://github.com/dcc-mcp/dcc-mcp-blender/commit/f58de0fd8944c32c69c0063c9bd1318520356c00))
* sync bl_info version to 0.1.6 to match release-please bump ([0e759d5](https://github.com/dcc-mcp/dcc-mcp-blender/commit/0e759d54bdca63512a024a16ee5026b8e2665f77))
* update test version assertions to match 0.1.6 release-please bump ([960ee0f](https://github.com/dcc-mcp/dcc-mcp-blender/commit/960ee0fceed03da5cef57669ad9d88b58f8ef1aa))
* use dynamic version in addon packaging tests instead of hardcoded value ([be42e94](https://github.com/dcc-mcp/dcc-mcp-blender/commit/be42e94cec531c47731cbf949505141ed8fb4e86))

## [0.1.6](https://github.com/loonghao/dcc-mcp-blender/compare/v0.1.5...v0.1.6) (2026-06-01)


### Features

* add latest dcc-mcp-core integrations and agent install skill ([3bfd7fb](https://github.com/loonghao/dcc-mcp-blender/commit/3bfd7fb75c1705be5079851a0624e65f9aecd2fc))
* update core integrations alignment with core-0.17.47 ([2fc658c](https://github.com/loonghao/dcc-mcp-blender/commit/2fc658c58bd836438ec7eea34f79518ed40faadc))


### Bug Fixes

* align bl_info version to 0.1.5 in addon entry and tests ([67dd390](https://github.com/loonghao/dcc-mcp-blender/commit/67dd3909a5a6dd5647274cc068431c2953dcc6d6))

## [0.1.5](https://github.com/loonghao/dcc-mcp-blender/compare/v0.1.4...v0.1.5) (2026-05-26)


### Features

* add blender asset validation pipeline tools ([#55](https://github.com/loonghao/dcc-mcp-blender/issues/55)) ([8ccce34](https://github.com/loonghao/dcc-mcp-blender/commit/8ccce34f1ca0c20a343a2d3094d46ea2324d2f08))
* add blender dev diagnostic tools ([883d932](https://github.com/loonghao/dcc-mcp-blender/commit/883d93262cf44730f88e58efc67f314a56acc935))
* add blender interchange export tools ([ed7e43c](https://github.com/loonghao/dcc-mcp-blender/commit/ed7e43cf05413280fa0eb670cc4209b7c6d3fda6))
* add blender light rig environment tools ([c7ed744](https://github.com/loonghao/dcc-mcp-blender/commit/c7ed7449b1d1b52bc72b0b646d60a133e59e53f6))
* add blender material library bake tools ([#56](https://github.com/loonghao/dcc-mcp-blender/issues/56)) ([340f09a](https://github.com/loonghao/dcc-mcp-blender/commit/340f09a6ad4a90f06d3c53daf9e26fecc712afef))
* add blender mesh and scene operations ([ea48a18](https://github.com/loonghao/dcc-mcp-blender/commit/ea48a184bd5a9c40c7d2619047b88b2cf5ff16b8))
* add blender rigging and pose operations ([a8bb237](https://github.com/loonghao/dcc-mcp-blender/commit/a8bb237685b72a044693bf1b23c0d0bf92c5f854))
* add blender uv operations skill ([1481eb7](https://github.com/loonghao/dcc-mcp-blender/commit/1481eb75f4835eb8dfcf31eab047140e69eef03e))
* expand blender node graph tools ([d463d28](https://github.com/loonghao/dcc-mcp-blender/commit/d463d2810cc5dc68f3e04930ac69ef005ee1febe))
* expand blender simulation physics tools ([56994e8](https://github.com/loonghao/dcc-mcp-blender/commit/56994e8f84b0ea19315e03acd823fa46c71d648b))


### Bug Fixes

* align blender dispatcher with core pump ([81b382a](https://github.com/loonghao/dcc-mcp-blender/commit/81b382aaedf343f65829c2b73843e14a2dcdd26b))
* repair blender addon startup ([008c078](https://github.com/loonghao/dcc-mcp-blender/commit/008c078edaff1dd7d39de9022673ecd2dc66629b))


### Code Refactoring

* simplify blender dispatcher with core interfaces ([f86d663](https://github.com/loonghao/dcc-mcp-blender/commit/f86d663b689163332a30039a2662419194c6aadb))


### Documentation

* add blender skills index ([812aac4](https://github.com/loonghao/dcc-mcp-blender/commit/812aac4fe597f60ba9ada187f30fe2034d812815))

## [0.1.4](https://github.com/loonghao/dcc-mcp-blender/compare/v0.1.3...v0.1.4) (2026-05-24)


### Features

* expand blender mcp skills ([f7c2f4e](https://github.com/loonghao/dcc-mcp-blender/commit/f7c2f4e20206f2ebf190eea2c052c0d61d01a357))

## [0.1.3](https://github.com/loonghao/dcc-mcp-blender/compare/v0.1.2...v0.1.3) (2026-05-18)


### Features

* add _env module and dispatcher module for Blender MCP server ([b1f7597](https://github.com/loonghao/dcc-mcp-blender/commit/b1f7597508d609a0d5d713c61c23d2633f27628a))
* add blender-dev-build-link-core-win (align with Maya) ([05a3dcb](https://github.com/loonghao/dcc-mcp-blender/commit/05a3dcb0643dcf2644d5a977128a602b0ddc6d53))
* add justfile and tools for local Blender development ([5bac68d](https://github.com/loonghao/dcc-mcp-blender/commit/5bac68dac54b04680797a3d02b337b2f38839cac))
* align addon packaging with core 0.17.5 ([091a19c](https://github.com/loonghao/dcc-mcp-blender/commit/091a19c8ef9eb2f867769bf2920c68b8293eb189))
* align with dcc-mcp-core 0.17.2 API (add diagnostics/execution options) ([d1d7a49](https://github.com/loonghao/dcc-mcp-blender/commit/d1d7a49904e2d62a99d7540c8db8d4f8ef6c6a23))
* expand Blender host skills and release flow ([ccc6b77](https://github.com/loonghao/dcc-mcp-blender/commit/ccc6b7785e91929e7ce9f22eaf75b7a9d3385992))


### Bug Fixes

* add blender callable dispatcher ([ce5fe91](https://github.com/loonghao/dcc-mcp-blender/commit/ce5fe916a46bbd28c7eaf9284fa911ab93263ec1))
* export obj without ui context ([30c478c](https://github.com/loonghao/dcc-mcp-blender/commit/30c478c1188ef3b7a4fb4cd701307b6e452b7673))
* migrate blender skills metadata schema ([4d41b71](https://github.com/loonghao/dcc-mcp-blender/commit/4d41b716a0106c2efc39c4fbdb2cb5d94f99ff84))
* resolve active object in headless blender ([ba644e6](https://github.com/loonghao/dcc-mcp-blender/commit/ba644e6e2d4a43bb5f00002d039b0b57ed06ba30))


### Code Refactoring

* inherit DccServerBase from dcc-mcp-core, upgrade to &gt;=0.12.29 ([#10](https://github.com/loonghao/dcc-mcp-blender/issues/10)) ([4a453c5](https://github.com/loonghao/dcc-mcp-blender/commit/4a453c5929c89a1dfe2fcf7d57ef2c1f75b4f81c))

## [0.1.2](https://github.com/loonghao/dcc-mcp-blender/compare/dcc-mcp-blender-v0.1.1...dcc-mcp-blender-v0.1.2) (2026-04-15)


### Features

* upgrade to dcc-mcp-core v0.12.24 — progressive loading, multi-instance gateway, more Blender E2E versions ([#6](https://github.com/loonghao/dcc-mcp-blender/issues/6)) ([68dda54](https://github.com/loonghao/dcc-mcp-blender/commit/68dda54941e1bd388171e80bf263dd41051f6536))


### Bug Fixes

* **ci:** add E2E tests and fix Windows/macOS CI issues ([#3](https://github.com/loonghao/dcc-mcp-blender/issues/3)) ([1326b9b](https://github.com/loonghao/dcc-mcp-blender/commit/1326b9b79d3200a82f3483b175b549b1f57415ff))
* **ci:** add shell: bash for release zip step + add Python 3.7 support ([#4](https://github.com/loonghao/dcc-mcp-blender/issues/4)) ([1ec1377](https://github.com/loonghao/dcc-mcp-blender/commit/1ec137733619fe4260fb1044ffc13377fe624151))
* **ci:** resolve all CI failures on main ([ec69825](https://github.com/loonghao/dcc-mcp-blender/commit/ec69825117bee7249002c25de43add664aba7b50))

## [0.1.1](https://github.com/loonghao/dcc-mcp-blender/compare/dcc-mcp-blender-v0.1.0...dcc-mcp-blender-v0.1.1) (2026-04-12)


### Features

* initial project setup for dcc-mcp-blender ([7c68634](https://github.com/loonghao/dcc-mcp-blender/commit/7c686340d2de7878800b2c9d9ac8ba0f699d6e96))


### Tests

* add comprehensive unit tests and E2E test suite (133 tests) ([#1](https://github.com/loonghao/dcc-mcp-blender/issues/1)) ([298bd7b](https://github.com/loonghao/dcc-mcp-blender/commit/298bd7bb0af4098e3d2b4a51a51df5207c2e433a))
