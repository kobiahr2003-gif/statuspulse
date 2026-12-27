output "public_ip" {
  description = "Public IP of the StatusPulse server"
  value       = aws_instance.statuspulse.public_ip
}

output "ssh_command" {
  description = "Command to connect to the server"
  value       = "ssh -i ~/.ssh/statuspulse-aws ubuntu@${aws_instance.statuspulse.public_ip}"
}
