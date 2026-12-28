package main

# Deny deployments without resource limits
deny[msg] {
    object.get(input, "kind", "") == "Deployment"
    container := input.spec.template.spec.containers[_]
    not container.resources.limits.cpu
    msg := sprintf("Container '%s' must specify CPU resource limits", [container.name])
}

deny[msg] {
    object.get(input, "kind", "") == "Deployment"
    container := input.spec.template.spec.containers[_]
    not container.resources.limits.memory
    msg := sprintf("Container '%s' must specify memory resource limits", [container.name])
}

# Deny privileged containers
deny[msg] {
    object.get(input, "kind", "") == "Deployment"
    container := input.spec.template.spec.containers[_]
    container.securityContext.privileged == true
    msg := sprintf("Container '%s' must not be run in privileged mode", [container.name])
}
