# G3 OTA Release Repository

This repository hosts immutable firmware and resource artifacts for the BRY88BBA15G custom update catalog.

## 一键发布 / One-click Dev publication

[Publish G3 firmware (one click)](https://github.com/doa2011/g3-ota/actions/workflows/publish-g3.yml) → Run workflow → main → publish。

前端仅文档变更时保留当前锁；构建相关变化时先等待或触发前端 CI，校验 Release，并创建仅更新 frontend.lock.json 的 hotfix PR。合并该 PR 后重新运行发布；未合并不编译正式固件。MCU 源码锁与当前 Dev 一致时复用并核验原固件，否则重新编译。最终核验三端提交、前端 SHA-256、ESP32 签名和线上固件摘要。preflight 只检查，不编译或发布。

跨仓库令牌 G3_CI_DISPATCH_TOKEN 需要前端 Actions write、ESP32 Actions/Contents/Pull requests write、MCU Actions write 及相应读取权限。原签名环境不变；仅发布 Dev。

## 最近成功 CI 测试与发布

[Build or publish G3 from latest successful CI](https://github.com/doa2011/g3-ota/actions/workflows/publish-latest-ci.yml) 提供两种模式：test_build 自动选取本仓库最近成功的前端 CI（可选指定分支/Run ID），锁定准确归档，基于指定已合入 main 的 ESP32 成功 CI 建立独立测试分支并重新编译，复用精确锁定 MCU 的成功 CI；测试产物供本地未签名升级，不自动合并或发布。publish_ci 直接使用指定分支最近成功的 ESP32 CI 和精确匹配的 MCU CI，校验并签名发布 Dev；不把未合并源码交给签名环境。若同提交的新旧二进制不一致，停止而非覆盖不可变 Release。preflight 只选择和校验。现有正式发布入口不变。
