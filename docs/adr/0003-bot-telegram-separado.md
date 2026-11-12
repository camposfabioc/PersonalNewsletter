# Bot do Telegram próprio, separado do EmailTriage

A newsletter usa um bot do Telegram novo, não o do EmailTriage que já roda no mesmo Pi. Dois processos lendo o mesmo bot via `getUpdates` disputam as mesmas mensagens, e o Feedback da newsletter poderia ser consumido pelo EmailTriage (e vice-versa). Unificar os dois num só bot exigiria um roteador comum entre projetos independentes.
