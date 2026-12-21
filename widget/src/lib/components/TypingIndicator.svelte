<script lang="ts">
</script>

<div class="cw-typing">
  <div class="cw-typing__bubble">
    <span class="cw-typing__dot"></span>
    <span class="cw-typing__dot"></span>
    <span class="cw-typing__dot"></span>
  </div>
</div>

<style>
  .cw-typing {
    display: flex;
    justify-content: flex-start;
    margin-bottom: 12px;
    animation: cw-fadeIn 0.2s ease-out;
  }

  .cw-typing__bubble {
    display: flex;
    align-items: center;
    gap: 4px;
    padding: 12px 16px;
    background: #f0f0f0;
    border-radius: 16px;
    border-bottom-left-radius: 4px;
  }

  .cw-typing__dot {
    width: 8px;
    height: 8px;
    background: #888888;
    border-radius: 50%;
    animation: cw-bounce 1.4s infinite ease-in-out both;
  }

  .cw-typing__dot:nth-child(1) {
    animation-delay: -0.32s;
  }

  .cw-typing__dot:nth-child(2) {
    animation-delay: -0.16s;
  }

  .cw-typing__dot:nth-child(3) {
    animation-delay: 0s;
  }

  @keyframes cw-bounce {
    0%, 80%, 100% {
      transform: scale(0.6);
      opacity: 0.5;
    }
    40% {
      transform: scale(1);
      opacity: 1;
    }
  }

  @keyframes cw-fadeIn {
    from {
      opacity: 0;
      transform: translateY(8px);
    }
    to {
      opacity: 1;
      transform: translateY(0);
    }
  }
</style>
