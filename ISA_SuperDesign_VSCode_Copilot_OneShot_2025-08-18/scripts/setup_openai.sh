#!/bin/bash
echo "Please enter your OpenAI API key:"
read OPENAI_API_KEY

if [ -z "$OPENAI_API_KEY" ]
then
  echo "No API key entered. Exiting."
  exit 1
fi

echo "OPENAI_API_KEY=$OPENAI_API_KEY" > .env
echo "ISA_LLM_PROVIDER=openai" >> .env

echo ".env file created successfully."
echo "You can now run the application with the OpenAI model."
