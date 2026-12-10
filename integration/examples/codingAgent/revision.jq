# Apply the published coding tool set while preserving the recipe's other grants.
.revision += 1
| .permissions.allowedTools |= (. + $coding[0].permissions.allowedTools + [$observation] | unique)
| .permissions.requireApproval |= (. + $coding[0].permissions.requireApproval | unique)
