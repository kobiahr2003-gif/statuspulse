variable "region" {
  description = "AWS region"
  type        = string
  default     = "eu-central-1"
}

variable "instance_type" {
  description = "EC2 instance type (4GB RAM for k3s + monitoring)"
  type        = string
  default     = "c7i-flex.large"
}

variable "my_ip" {
  description = "Your public IP as CIDR, e.g. 203.0.113.7/32"
  type        = string

  validation {
    condition     = can(cidrhost(var.my_ip, 0)) && var.my_ip != "0.0.0.0/0"
    error_message = "my_ip must be a single IP like 203.0.113.7/32, never 0.0.0.0/0."
  }
}

variable "public_key_path" {
  description = "Path to the SSH public key"
  type        = string
  default     = "~/.ssh/statuspulse-aws.pub"
}
