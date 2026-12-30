variable "aws_region" {
  type    = string
  default = "us-east-1"
}

variable "project_prefix" {
  type    = string
  default = "eip"
}

variable "environment" {
  type    = string
  default = "staging"
}

variable "vpc_id" {
  type    = string
  default = "vpc-00000000"
}

variable "db_instance_class" {
  type    = string
  default = "db.t4g.micro"
}

variable "db_allocated_storage_gb" {
  type    = number
  default = 20
}

variable "db_username" {
  type    = string
  default = "eip_admin"
}

variable "db_password" {
  type      = string
  sensitive = true
}
